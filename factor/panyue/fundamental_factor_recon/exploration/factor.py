"""Factor: RECON_QUART_EP + 12 companion factors
SPEC: factor/research/panyue/fundamental_factor_recon/SPEC.md (v0.3.0)

基本面因子截面回归重构 — 东方证券 杨怡玲 2024
13 个独立 Factor 类, 共享 slog→OLS→残差 统一框架
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess


MV_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"
INDUSTRY_FIELD = "ricequant_cn_eq_stock_industry_change_industry_code"
QUART_E_FIELD = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0"
TTM_E_FIELD = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0"
QUART_S_FIELD = "ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0"
QUART_CFOA_FIELD = (
    "ricequant_cn_eq_stock_financial_1d_cash_flow_from_operating_activities_mrq_0"
)
BOOK_FIELD = "ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi"
CASH_EQUAL_FIELD = "ricequant_cn_eq_stock_financial_1d_cash_equivalent_mrq_0"
DIV_CASH_FIELD = "gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb"
DIV_FLAG_FIELD = "gild_cn_eq_stock_dividinfo_event_ifdividend"
DIV_PROC_FIELD = "gild_cn_eq_stock_dividinfo_event_eventprocedure"
DIV_EXDATE_FIELD = "gild_cn_eq_stock_dividinfo_event_exdividate_days"
CON_NP_ROLL_FIELD = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll"

_IMPLEMENTED_DIV_PROC = 3131.0
_DIVIDEND_YES = 1.0
_DAY_NS = 86_400_000_000_000


# ── 统一后处理管线 (SPEC §4.1 Step 5) ──
# ε → MAD 去极值 → Z-score → 市值+行业中性化 → MAD 去极值 → Z-score
_POST = (
    PostProcess("winsorize_mad_1", "winsorize",
                {"sigma": 3.0, "mode": "clip"}, index=0),
    PostProcess("zscore_1", "standardize",
                {"method": "zscore"}, index=5),
    PostProcess("neutralize_size", "neutralize", {
        "field": MV_FIELD,
        "method": "ols_residual", "transform": "log",
    }, index=10),
    PostProcess("neutralize_industry", "neutralize", {
        "field": INDUSTRY_FIELD,
        "method": "demean", "as_industry_dummy": True,
    }, index=15),
    PostProcess("winsorize_mad_2", "winsorize",
                {"sigma": 3.0, "mode": "clip"}, index=20),
    PostProcess("zscore_2", "standardize",
                {"method": "zscore"}, index=25),
)


# ── 共享工具 (SPEC §4.1 Step 1-4) ──

def _slog(x: pd.Series) -> pd.Series:
    """sign(x) · ln(|x| + 1)"""
    # Calendar reindex can upcast float32 financial rows to object; normalize
    # before numpy ufuncs to keep signed-log numeric and NaN-safe.
    s = pd.to_numeric(x, errors="coerce")
    arr = s.to_numpy(dtype="float64", na_value=np.nan)
    values = np.sign(arr) * np.log1p(np.abs(arr))
    return pd.Series(values, index=x.index, name=x.name)


def _cs_fill_winsorize(s: pd.Series) -> pd.Series:
    """截面中位数填充 + MAD 3 倍去极值"""
    if s.notna().sum() == 0:
        return s
    filled = s.fillna(s.median())
    med = filled.median()
    mad = (filled - med).abs().median()
    if mad < 1e-15:
        return filled
    return filled.clip(med - 3 * mad, med + 3 * mad)


def _regression_residual(a: pd.Series, b: pd.Series) -> pd.Series:
    """slog → fill → winsorize → OLS → residual"""
    sa = _cs_fill_winsorize(_slog(a))
    sb = _cs_fill_winsorize(_slog(b))
    mask = sa.notna() & sb.notna()
    n = mask.sum()
    if n < 10:
        return pd.Series(np.nan, index=a.index)
    y = sa[mask].values
    X = np.column_stack([sb[mask].values, np.ones(n)])
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    result = pd.Series(np.nan, index=a.index)
    result[mask] = y - X @ beta
    return result


def _epoch_day(ts: pd.Timestamp) -> int:
    return int(pd.Timestamp(ts).normalize().value // _DAY_NS)


def _implemented_cash_dividend_sum(
    data: dict,
    *,
    asof_date: pd.Timestamp,
    trailing_days: int,
) -> pd.Series:
    """Sum implemented cash-dividend events by ex-dividend date."""
    cash = data[DIV_CASH_FIELD]
    base_cols = cash.columns
    flag = data[DIV_FLAG_FIELD].reindex(index=cash.index, columns=base_cols)
    proc = data[DIV_PROC_FIELD].reindex(index=cash.index, columns=base_cols)
    exday = data[DIV_EXDATE_FIELD].reindex(index=cash.index, columns=base_cols)

    end_day = _epoch_day(asof_date)
    start_day = end_day - int(trailing_days)
    valid = (
        cash.gt(0.0)
        & flag.eq(_DIVIDEND_YES)
        & proc.eq(_IMPLEMENTED_DIV_PROC)
        & exday.gt(start_day)
        & exday.le(end_day)
    )
    return cash.where(valid).sum(axis=0, min_count=1)


# ── #1 单季EP ──

class Factor(BaseFactor):
    factor_code = "RECON_QUART_EP"
    factor_name = "回归重构单季EP"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季净利润对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(QUART_E_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        np_q = data[QUART_E_FIELD].iloc[-1]
        return _regression_residual(np_q, mv)


# ── #2 单季净利同比增速 ──

class ReconQuartNPYOYFactor(BaseFactor):
    factor_code = "RECON_QUART_NP_YOY"
    factor_name = "回归重构单季净利同比增速"
    author = "panyue"
    version = "0.3.0"
    category = "growth"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季净利润对去年同期绝对值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(QUART_E_FIELD, window=300),
    )
    post_processing = _POST

    def calc(self, data):
        np_q = data[QUART_E_FIELD]
        current = np_q.iloc[-1]
        offset = min(252, len(np_q) - 1)
        historical = np_q.iloc[-(offset + 1)]
        return _regression_residual(current, historical.abs())


# ── #3 EPTTM ──

class ReconEPTTMFactor(BaseFactor):
    factor_code = "RECON_EPTTM"
    factor_name = "回归重构EPTTM"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "TTM净利润对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(TTM_E_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        ttm_np = data[TTM_E_FIELD].iloc[-1]
        return _regression_residual(ttm_np, mv)


# ── #4 单季SP ──

class ReconQuartSPFactor(BaseFactor):
    factor_code = "RECON_QUART_SP"
    factor_name = "回归重构单季SP"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季营收对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(QUART_S_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        rev = data[QUART_S_FIELD].iloc[-1]
        return _regression_residual(rev, mv)


# ── #5 单季CFP ──

class ReconQuartCFPFactor(BaseFactor):
    factor_code = "RECON_QUART_CFP"
    factor_name = "回归重构单季CFP"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季经营现金流净额对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(QUART_CFOA_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        cf = data[QUART_CFOA_FIELD].iloc[-1]
        return _regression_residual(cf, mv)


# ── #6 BP ──

class ReconBPFactor(BaseFactor):
    factor_code = "RECON_BP"
    factor_name = "回归重构BP"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "净资产对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(BOOK_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        book = data[BOOK_FIELD].iloc[-1]
        return _regression_residual(book, mv)


# ── #7 现金估值 ──

class ReconCashValFactor(BaseFactor):
    factor_code = "RECON_CASH_VAL"
    factor_name = "回归重构现金估值"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "现金及等价物对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(CASH_EQUAL_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        cash = data[CASH_EQUAL_FIELD].iloc[-1]
        return _regression_residual(cash, mv)


# ── #8 股息率TTM ──

class ReconDivYieldTTMFactor(BaseFactor):
    factor_code = "RECON_DIV_YIELD_TTM"
    factor_name = "回归重构股息率TTM"
    author = "panyue"
    version = "0.3.1"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "TTM分红对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(DIV_CASH_FIELD, window=1000, preserve_pit_history=True),
        Dependency(DIV_FLAG_FIELD, window=1000, preserve_pit_history=True),
        Dependency(DIV_PROC_FIELD, window=1000, preserve_pit_history=True),
        Dependency(DIV_EXDATE_FIELD, window=1000, preserve_pit_history=True),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        asof_date = pd.Timestamp(data[MV_FIELD].index[-1])
        div_ttm = _implemented_cash_dividend_sum(
            data,
            asof_date=asof_date,
            trailing_days=365,
        ).reindex(mv.index)
        return _regression_residual(div_ttm, mv)


# ── #9 一致预期EP ──

class ReconConEPFactor(BaseFactor):
    factor_code = "RECON_CON_EP"
    factor_name = "回归重构一致预期EP"
    author = "panyue"
    version = "0.3.1"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "一致预期滚动净利润对总市值截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(CON_NP_ROLL_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        con_np_roll = data[CON_NP_ROLL_FIELD].iloc[-1]
        return _regression_residual(con_np_roll, mv)


# ── #10 单季ROE ──

class ReconQuartROEFactor(BaseFactor):
    factor_code = "RECON_QUART_ROE"
    factor_name = "回归重构单季ROE"
    author = "panyue"
    version = "0.3.0"
    category = "profit"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季净利润对净资产截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(BOOK_FIELD, window=1),
        Dependency(QUART_E_FIELD, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        np_q = data[QUART_E_FIELD].iloc[-1]
        book = data[BOOK_FIELD].iloc[-1]
        return _regression_residual(np_q, book)


# ── #11 DeltaROE ──

class ReconDeltaROEFactor(BaseFactor):
    factor_code = "RECON_DELTA_ROE"
    factor_name = "回归重构DeltaROE"
    author = "panyue"
    version = "0.3.0"
    category = "growth"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季净利润同比变化对净资产截面回归残差"
    origin = "research_replication"

    dependencies = (
        Dependency(MV_FIELD, window=1),
        Dependency(BOOK_FIELD, window=1),
        Dependency(QUART_E_FIELD, window=300),
    )
    post_processing = _POST

    def calc(self, data):
        np_q = data[QUART_E_FIELD]
        book = data[BOOK_FIELD].iloc[-1]
        current = np_q.iloc[-1]
        offset = min(252, len(np_q) - 1)
        historical = np_q.iloc[-(offset + 1)]
        delta_e = current - historical
        return _regression_residual(delta_e, book)


# ── #12 EPTTM 滚动 ZScore ──

class ReconEPTTMZScoreFactor(BaseFactor):
    factor_code = "RECON_EPTTM_ZSCORE"
    factor_name = "回归重构EPTTM滚动ZScore"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "回归重构EPTTM的滚动244日Z标准化"
    origin = "research_replication"

    dependencies = (
        Dependency("RECON_EPTTM", window=244),
    )
    post_processing = _POST

    def calc(self, data):
        epttm = data["RECON_EPTTM"]
        current = epttm.iloc[-1]
        ts_mean = epttm.mean()
        ts_std = epttm.std()
        ts_std = ts_std.replace(0, np.nan)
        return (current - ts_mean) / ts_std


# ── #13 PB-ROE ──

class ReconPBROEFactor(BaseFactor):
    factor_code = "RECON_PB_ROE"
    factor_name = "回归重构PB-ROE"
    author = "panyue"
    version = "0.3.0"
    category = "value"
    market = "CN_STOCK"
    frequency = "M"
    description = "回归重构BP排名减ROE排名"
    origin = "research_replication"

    dependencies = (
        Dependency("RECON_BP", window=1),
        Dependency("RECON_QUART_ROE", window=1),
    )
    post_processing = _POST

    def calc(self, data):
        bp = data["RECON_BP"].iloc[-1]
        roe = data["RECON_QUART_ROE"].iloc[-1]
        rank_pb = (-bp).rank(pct=True)
        rank_roe = roe.rank(pct=True)
        return rank_roe - rank_pb
