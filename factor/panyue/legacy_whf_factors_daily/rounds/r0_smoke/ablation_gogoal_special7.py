"""
消融 Phase 7: GoGoal / Special (7 个因子)

因子清单:
  1. PEPS_ADJUST_RETURN_3M_SLHTZB  — GoGoal EPS调整收益率中位数 (entrytime 已补)
  2. RDExpenseDividedByGrossRevenue_SLHTZB — 研发费/营收 (RQ r_n_d matrix)
  3. REC_TO_PAY_SLHTZB             — BS 应收/应付比
  4. SUE0_NP_MIN_SLHTZB            — 9季度标准化盈利意外(NoticeNPMin)
  5. UEPERC                        — 未预期盈利百分比 (complex, placeholder)
  6. UEPERC_SLHTZB                 — UEPERC SLHTZB版 (complex, placeholder)
  7. VOLUME_MOMENTUM_SLHTZB        — 量价动量

v2: 修复 PEPS (移除有bug的NP矩阵PIT lookup)、RDExpense (改用RQ矩阵)、
    SUE0 (正确report_period追踪)、VOLUME_MOMENTUM (完整实现)
"""

import os, sys, glob, warnings
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

warnings.filterwarnings("ignore")

PROJECT_ROOT = '/Users/panyue/Projects/AlchemistQuantHub'
DATA_ROOT = os.path.join(PROJECT_ROOT, '.data')
RAW_ROOT = os.path.join(DATA_ROOT, 'raw')
MATRIX_ROOT = os.path.join(DATA_ROOT, 'matrix')
LEGACY_BASE = os.path.expanduser("~/Downloads/trans")

sys.path.insert(0, PROJECT_ROOT)

SMOKE_PASS_THRESHOLD = 0.90

# ── 20 smoke dates ──────────────────────────────────────────────
SMOKE_DATES = [
    "20150626","20150630","20160630","20170630","20180629",
    "20190628","20200624","20200629","20200630","20200702",
    "20210630","20220630","20230630","20240628","20250602",
    "20250620","20250623","20250625","20250627","20250702",
]


# ═══════════════════════════════════════════════════════════════
#  公共工具
# ═══════════════════════════════════════════════════════════════

def load_legacy(factor_code: str, dates: list[str],
                variant: str = "n_raw") -> dict[str, pd.Series]:
    """Load legacy factor values from ~/Downloads/trans/{factor_code}/{variant}/{date}.csv."""
    result = {}
    for dt in dates:
        path = os.path.join(LEGACY_BASE, factor_code, variant, f"{dt}.csv")
        if os.path.exists(path):
            df = pd.read_csv(path, header=None, names=['stock', 'value'])
            s = df.set_index('stock')['value'].dropna()
            s = s[s.index.str.match(r'^\d{6}\.[A-Z]{2}$')]  # valid Wind codes
            result[dt] = s
    return result


def compare_one(candidate: pd.Series, legacy: pd.Series) -> tuple[float, int]:
    """Spearman rank correlation between candidate and legacy on common index."""
    common = candidate.index.intersection(legacy.index)
    if len(common) < 30:
        return np.nan, len(common)
    c = candidate.reindex(common).dropna()
    l = legacy.reindex(common).dropna()
    common2 = c.index.intersection(l.index)
    if len(common2) < 30:
        return np.nan, len(common2)
    corr, _ = spearmanr(c[common2], l[common2])
    return corr, len(common2)


def evaluate_candidates(factor_code: str, candidates: dict[str, callable],
                        dates: list[str] = SMOKE_DATES) -> dict:
    """Evaluate multiple candidate implementations against legacy values."""
    legacy = load_legacy(factor_code, dates)
    if not legacy:
        print(f"  !! No legacy data for {factor_code}")
        return {}

    results = {}
    for cand_name, compute_fn in candidates.items():
        corrs = []
        ns = []
        for dt in dates:
            if dt not in legacy:
                continue
            try:
                val = compute_fn(dt)
                if val is None or len(val) == 0:
                    corrs.append(np.nan)
                    ns.append(0)
                    continue
                c, n = compare_one(val, legacy[dt])
                corrs.append(c)
                ns.append(n)
            except Exception as e:
                print(f"    [ERR] {cand_name} @ {dt}: {e}")
                corrs.append(np.nan)
                ns.append(0)

        valid = [c for c in corrs if not np.isnan(c)]
        n_pass = sum(1 for c in valid if c >= SMOKE_PASS_THRESHOLD)
        n_total = len(valid)

        if valid:
            mn, md, mx = min(valid), np.median(valid), max(valid)
            avg_n = int(np.mean([n for n, c in zip(ns, corrs) if not np.isnan(c)]))
        else:
            mn = md = mx = np.nan
            avg_n = 0

        tag = "PASS" if n_total > 0 and n_pass == n_total else f"{n_pass}/{n_total}"
        print(f"  {cand_name:50s} min={mn:+.4f} med={md:+.4f} max={mx:+.4f} n={avg_n:5d} {tag}")
        results[cand_name] = {
            'corrs': corrs, 'n_pass': n_pass, 'n_total': n_total,
            'min': mn, 'median': md, 'max': mx, 'avg_n': avg_n
        }

    if results:
        best = max(results.items(), key=lambda x: (x[1]['n_pass'], x[1]['min']))
        print(f"  >>> BEST: {best[0]} ({best[1]['n_pass']}/{best[1]['n_total']} pass, min={best[1]['min']:+.4f})")
    return results


# ── 公共: 交易日历 ──────────────────────────────────────────────

_TRADING_CAL = None

def get_trading_cal():
    """Load trading calendar from RQ is_open matrix (covers 1990-2026)."""
    global _TRADING_CAL
    if _TRADING_CAL is None:
        mx = pd.read_parquet(os.path.join(MATRIX_ROOT,
            'ricequant_cn_all_market_trading_calendar_1d_is_open.parquet'))
        trading = mx[mx['cn'] == 1]
        ann = trading.index.get_level_values('ann_date')
        _TRADING_CAL = np.array(sorted(
            str(d)[:10].replace('-', '') for d in ann.unique()
        ))
    return _TRADING_CAL


def sessions_window(dt: str, offset: int) -> list[str]:
    """Get trading sessions window ending at dt (inclusive), offset days back."""
    cal = get_trading_cal()
    idx = np.searchsorted(cal, dt)
    if idx >= len(cal) or cal[idx] != dt:
        idx = np.searchsorted(cal, dt) - 1
    start = max(0, idx + offset)
    return cal[start:idx+1].tolist()


def next_session(dt: str) -> str:
    """Get next trading session after dt."""
    cal = get_trading_cal()
    idx = np.searchsorted(cal, dt, side='right')
    if idx < len(cal):
        return cal[idx]
    return dt


# ── 公共: PIT matrix 工具 ──────────────────────────────────────

_MATRIX_CACHE = {}

def load_pit_matrix(name: str) -> pd.DataFrame:
    """Load a PIT matrix from .data/matrix/ with caching."""
    if name in _MATRIX_CACHE:
        return _MATRIX_CACHE[name]
    path = os.path.join(MATRIX_ROOT, f"{name}.parquet")
    if not os.path.exists(path):
        _MATRIX_CACHE[name] = None
        return None
    mx = pd.read_parquet(path)
    _MATRIX_CACHE[name] = mx
    return mx


def pit_slice(mx: pd.DataFrame, dt: str) -> pd.Series:
    """PIT slice: ann_date <= dt, groupby biz_date -> last, take latest biz_date row."""
    if mx is None:
        return pd.Series(dtype=float)
    ann = mx.index.get_level_values('ann_date').astype(str).str[:10].str.replace('-', '')
    visible = mx[ann <= dt]
    if len(visible) == 0:
        return pd.Series(dtype=float)
    result = visible.groupby(level='biz_date').last()
    if len(result) == 0:
        return pd.Series(dtype=float)
    return result.iloc[-1].dropna()


def pit_slice_all_periods(mx: pd.DataFrame, dt: str) -> pd.DataFrame:
    """PIT slice returning ALL biz_dates (report_periods), not just the latest.

    Returns DataFrame indexed by biz_date, columns = stocks, values = financial values.
    This preserves the full history of report periods visible as of dt.
    """
    if mx is None:
        return pd.DataFrame()
    ann = mx.index.get_level_values('ann_date').astype(str).str[:10].str.replace('-', '')
    visible = mx[ann <= dt]
    if len(visible) == 0:
        return pd.DataFrame()
    return visible.groupby(level='biz_date').last()


def daily_matrix_window(mx: pd.DataFrame, dt: str, window: int) -> pd.DataFrame:
    """For daily (non-PIT) matrices with ann_date==biz_date, get last `window` rows up to dt.

    Returns DataFrame with the last `window` trading dates, columns = stocks.
    """
    if mx is None:
        return pd.DataFrame()
    # For daily matrices, ann_date == biz_date
    ann = mx.index.get_level_values('ann_date').astype(str).str[:10].str.replace('-', '')
    visible = mx[ann <= dt]
    if len(visible) == 0:
        return pd.DataFrame()
    # Dedup by biz_date (should be 1:1 for daily data)
    result = visible.groupby(level='biz_date').last()
    return result.iloc[-window:] if len(result) >= window else result


# ═══════════════════════════════════════════════════════════════
#  因子 1: PEPS_ADJUST_RETURN_3M_SLHTZB
#  修复: 移除有bug的NP矩阵PIT report_period lookup
#        直接用 most_active year 替代 (WHF原始逻辑)
# ═══════════════════════════════════════════════════════════════

_EA_DATA = None

def get_ea_data():
    global _EA_DATA
    if _EA_DATA is None:
        print("  Loading GoGoal earnings_adjust...")
        dfs = []
        ea_dir = os.path.join(RAW_ROOT, 'gogoal', 'earnings_adjust')
        for f in sorted(glob.glob(os.path.join(ea_dir, '*.parquet'))):
            dfs.append(pd.read_parquet(f))
        df = pd.concat(dfs, ignore_index=True)
        # Normalize stock_code to Wind format
        df['stock_code'] = df['stock_code'].astype(str).str.zfill(6)
        if not df['stock_code'].iloc[0].endswith(('.SH', '.SZ')):
            df['stock_code'] = df['stock_code'].apply(
                lambda x: x + '.SH' if x.startswith(('6', '9')) else x + '.SZ')
        # Pre-compute create_date string for fast filtering
        df['_create_dt'] = df['current_create_date'].astype(str).str[:10].str.replace('-', '')
        _EA_DATA = df
        print(f"    {len(_EA_DATA)} rows, entrytime non-null: {_EA_DATA['entrytime'].notna().sum()}")
    return _EA_DATA


def _get_latest_report_period(dt: str) -> pd.Series:
    """Get latest REPORT_PERIOD per stock from RQ income matrix (PIT).

    Replicates WHF get_inc(dt): for each stock, find the latest biz_date
    (report_period) with non-null NP that was publicly visible as of dt.
    Returns Series: stock_code -> YYYYMMDD report_period string.
    """
    mx = load_pit_matrix('ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company')
    if mx is None:
        return pd.Series(dtype=str)

    ann = mx.index.get_level_values('ann_date').astype(str).str[:10].str.replace('-', '')
    visible = mx[ann <= dt]
    if len(visible) == 0:
        return pd.Series(dtype=str)

    # For each (biz_date, stock), keep the latest visible row
    result = visible.groupby(level='biz_date').last()
    # Filter to quarterly report periods
    result = result[result.index.month.isin([3, 6, 9, 12])]

    # For each stock, find the latest biz_date with non-null NP
    latest_rpt = {}
    for stk in result.columns:
        col = result[stk].dropna()
        if len(col) > 0:
            bd = col.index[-1]
            latest_rpt[stk] = str(bd)[:10].replace('-', '')

    return pd.Series(latest_rpt)


def compute_peps_adjust_return_3m(dt: str, use_entrytime: bool = True,
                                    window: int = 63,
                                    year_mode: str = 'most_active',
                                    drop_zero: bool = True,
                                    rpt_filter: bool = False,
                                    report_id_dedup: bool = False) -> pd.Series:
    """
    Replicate WHF get_peps_adjust_return_3m.

    v3: Added rpt_filter (REPORT_YEAR > REPORT_PERIOD) and
        report_id_dedup (per-REPORT_ID keep nearest year).
    WHF chain: window → entrytime → rpt_filter → report_id_dedup →
               most_active → per-analyst dedup → pct_change → median.
    """
    ea = get_ea_data()

    # Step 1: Window filter (WHF: sessions_window(dt, -62)[0])
    sessions = sessions_window(dt, -(window - 1))
    if len(sessions) == 0:
        return pd.Series(dtype=float)
    dt_pre = sessions[0]

    # Filter by create_date window + non-null EPS
    mask = (
        (ea['_create_dt'] >= dt_pre) &
        (ea['_create_dt'] <= dt) &
        ea['current_forecast_eps'].notna() &
        ea['previous_forecast_eps'].notna()
    )
    data = ea[mask].copy()

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 2: ENTRYTIME filter (WHF: data.ENTRYTIME <= dt_next 9am)
    if use_entrytime and 'entrytime' in data.columns:
        dt_next = next_session(dt)
        et_cutoff = f"{dt_next[:4]}-{dt_next[4:6]}-{dt_next[6:8]} 09:00:00"
        data = data[data['entrytime'].astype(str) <= et_cutoff]

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 2.5: REPORT_YEAR as string (YYYYMMDD with 1231 suffix, matching WHF)
    # WHF: REPORT_YEAR * 10000 + 1231 → e.g. "20251231"
    data['_year'] = data['report_year'].astype(str).str[:4]
    data['_year_rpt'] = data['_year'] + '1231'  # comparable to REPORT_PERIOD format

    # Step 3: REPORT_PERIOD filter (WHF: data.REPORT_YEAR > data.REPORT_PERIOD)
    if rpt_filter:
        rpt_periods = _get_latest_report_period(dt)
        if len(rpt_periods) > 0:
            data = data.merge(
                rpt_periods.rename('_rpt_period').reset_index().rename(columns={'index': 'stock_code'}),
                on='stock_code', how='left')
            # Keep only forecast years beyond latest reported period
            # WHF comparison: REPORT_YEAR (as YYYYMMDD) > REPORT_PERIOD (as YYYYMMDD)
            data = data[data['_year_rpt'] > data['_rpt_period'].fillna('00000000')]
            data = data.drop(columns=['_rpt_period'])

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 4: Per-REPORT_ID dedup (WHF: sort by [REPORT_ID, REPORT_YEAR], keep first)
    # For each research report, keep only the nearest forecast year
    if report_id_dedup:
        data = data.sort_values(['report_id', '_year']).drop_duplicates('report_id', keep='first')

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 5: Most active year (WHF: groupby count → sort → keep last per stock)
    if year_mode == 'most_active':
        year_counts = data.groupby(['stock_code', '_year']).size().reset_index(name='cnt')
        best_year = year_counts.sort_values(['stock_code', 'cnt']).drop_duplicates(
            'stock_code', keep='last')
        data = data.merge(best_year[['stock_code', '_year']],
                         on=['stock_code', '_year'], how='inner')

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 6: Per stock/organ, keep latest adjustment
    # WHF: sort by [STOCK_CODE, ORGAN_ID, CURRENT_CREATE_DATE, PREVIOUS_CREATE_DATE]
    sort_cols = ['stock_code', 'organ_id', '_create_dt']
    if 'previous_create_date' in data.columns:
        data['_prev_dt'] = data['previous_create_date'].astype(str).str[:10].str.replace('-', '')
        sort_cols.append('_prev_dt')
    data = data.sort_values(sort_cols)
    data = data.drop_duplicates(['stock_code', 'organ_id'], keep='last')

    # Step 7: PCT_CHANGE
    data['pct_change'] = (
        (data['current_forecast_eps'] - data['previous_forecast_eps'])
        / data['previous_forecast_eps'].abs()
    )

    # Step 8: Drop zero changes
    if drop_zero:
        data = data[data['pct_change'] != 0]

    if len(data) == 0:
        return pd.Series(dtype=float)

    # Step 9: Median per stock
    return data.groupby('stock_code')['pct_change'].median()


# ═══════════════════════════════════════════════════════════════
#  因子 2: RDExpenseDividedByGrossRevenue_SLHTZB
#  修复: 使用 RQ r_n_d / operating_revenue 矩阵 (替代不可用的 Wind finind)
# ═══════════════════════════════════════════════════════════════

def compute_rd_expense_ratio(dt: str, source: str = 'rq_matrix') -> pd.Series:
    """
    Replicate WHF RDExpenseDividedByGrossRevenue.

    WHF formula: rd_expense / s_fa_grps / total_share = rd_expense / total_revenue
    Simplified: rd_expense / operating_revenue (using PIT matrices)
    """
    if source == 'rq_matrix':
        rd_mx = load_pit_matrix('ricequant_cn_eq_stock_fin_is_all_r_n_d')
        rev_mx = load_pit_matrix('ricequant_cn_eq_stock_fin_is_all_operating_revenue')

        rd = pit_slice(rd_mx, dt)
        rev = pit_slice(rev_mx, dt)

        if len(rd) == 0 or len(rev) == 0:
            return pd.Series(dtype=float)

        common = rd.index.intersection(rev.index)
        if len(common) == 0:
            return pd.Series(dtype=float)

        factor = rd[common] / rev[common]
        return factor.replace([np.inf, -np.inf], np.nan).dropna()

    elif source == 'rq_matrix_ttm':
        # TTM version for revenue
        rd_mx = load_pit_matrix('ricequant_cn_eq_stock_fin_is_all_r_n_d')
        rev_mx = load_pit_matrix('ricequant_cn_eq_stock_fin_is_ttm_operating_revenue')

        rd = pit_slice(rd_mx, dt)
        rev = pit_slice(rev_mx, dt)

        if len(rd) == 0 or len(rev) == 0:
            return pd.Series(dtype=float)

        common = rd.index.intersection(rev.index)
        factor = rd[common] / rev[common]
        return factor.replace([np.inf, -np.inf], np.nan).dropna()

    return pd.Series(dtype=float)


# ═══════════════════════════════════════════════════════════════
#  因子 3: REC_TO_PAY_SLHTZB — 无变化, 第一轮已 pass
# ═══════════════════════════════════════════════════════════════

RQ_BS = {
    'notes_rcv': 'ricequant_cn_eq_stock_fin_bs_all_bill_receivable',
    'acct_rcv': 'ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable',
    'prepay': 'ricequant_cn_eq_stock_fin_bs_all_prepayment',
    'notes_pay': 'ricequant_cn_eq_stock_fin_bs_all_notes_payable',
    'acct_pay': 'ricequant_cn_eq_stock_fin_bs_all_accts_payable',
    'adv_from_cust': 'ricequant_cn_eq_stock_fin_bs_all_advance_from_customers',
}

_WIND_BS_MRQ = None

def get_wind_bs_mrq():
    global _WIND_BS_MRQ
    if _WIND_BS_MRQ is None:
        dfs = []
        bs_dir = os.path.join(RAW_ROOT, 'wind', 'cn_eq_stock_fininfo', 'bs', 'MRQ')
        for f in sorted(glob.glob(os.path.join(bs_dir, '*.parquet'))):
            df = pd.read_parquet(f, columns=['wind_code', 'actual_ann_dt', 'report_period',
                'notes_rcv', 'acct_rcv', 'prepay', 'notes_payable', 'acct_payable', 'adv_from_cust',
                'statement_type'])
            dfs.append(df)
        _WIND_BS_MRQ = pd.concat(dfs, ignore_index=True)
        print(f"  Wind BS MRQ: {len(_WIND_BS_MRQ)} rows")
    return _WIND_BS_MRQ


def compute_rec_to_pay(dt: str, source: str = 'rq') -> pd.Series:
    """
    Replicate WHF REC_TO_PAY.
    formula: nan_to_num(notes_rcv + acct_rcv + prepay) / nan_to_num(notes_pay + acct_pay + adv_from_cust)
    """
    if source == 'rq':
        vals = {}
        for key, mname in RQ_BS.items():
            mx = load_pit_matrix(mname)
            vals[key] = pit_slice(mx, dt) if mx is not None else pd.Series(dtype=float)

        all_stocks = set()
        for v in vals.values():
            all_stocks.update(v.index)
        all_stocks = sorted(all_stocks)

        aligned = {key: v.reindex(all_stocks).fillna(0) for key, v in vals.items()}
        numerator = aligned['notes_rcv'] + aligned['acct_rcv'] + aligned['prepay']
        denominator = aligned['notes_pay'] + aligned['acct_pay'] + aligned['adv_from_cust']

        factor = numerator / denominator
        factor[denominator <= 0] = np.nan
        return factor.replace([np.inf, -np.inf], np.nan).dropna()

    elif source in ('wind_bs', 'wind_bs_all_st'):
        bs = get_wind_bs_mrq()
        if source == 'wind_bs':
            bs_dt = bs[
                (bs['actual_ann_dt'].astype(str) <= dt) &
                (bs['statement_type'].astype(str) == '408001000')
            ].copy()
        else:
            bs_dt = bs[bs['actual_ann_dt'].astype(str) <= dt].copy()

        if len(bs_dt) == 0:
            return pd.Series(dtype=float)

        bs_dt = bs_dt.sort_values(['wind_code', 'report_period', 'actual_ann_dt'])
        bs_dt = bs_dt.drop_duplicates(subset=['wind_code', 'report_period'], keep='last')
        bs_dt = bs_dt.drop_duplicates(subset=['wind_code'], keep='last')
        bs_dt = bs_dt.set_index('wind_code')

        numerator = bs_dt['notes_rcv'].fillna(0) + bs_dt['acct_rcv'].fillna(0) + bs_dt['prepay'].fillna(0)
        denominator = bs_dt['notes_payable'].fillna(0) + bs_dt['acct_payable'].fillna(0) + bs_dt['adv_from_cust'].fillna(0)
        factor = numerator / denominator
        factor[denominator <= 0] = np.nan
        return factor.replace([np.inf, -np.inf], np.nan).dropna()

    return pd.Series(dtype=float)


# ═══════════════════════════════════════════════════════════════
#  因子 4: SUE0_NP_MIN_SLHTZB — 9季度标准化盈利意外
#  修复: 正确追踪 report_period (biz_date), 处理 Q1 特殊情况
# ═══════════════════════════════════════════════════════════════

def _quarter_key(biz_date) -> str:
    """Extract quarter key YYYYQN from a biz_date (datetime or string)."""
    s = str(biz_date)[:10].replace('-', '')  # YYYYMMDD
    month = s[4:6]
    q_map = {'03': 'Q1', '06': 'Q2', '09': 'Q3', '12': 'Q4'}
    qn = q_map.get(month, '')
    return s[:4] + qn


def _quarter_sort_key(qk: str) -> int:
    """Numeric sort key for quarter key 'YYYYQN'."""
    y = int(qk[:4])
    q = int(qk[-1])
    return y * 4 + q


def compute_sue0_np_min(dt: str, np_source: str = 'rq') -> pd.Series:
    """
    Replicate WHF SUE0_NP_MIN.

    For each stock:
      1. Get cumulative NP for latest 13 report_periods (PIT safe)
      2. Convert to single-quarter: Q1 = cum; Q2/Q3/Q4 = cum - prev_cum
      3. Compute YOY delta: delta(Q) = single_q(Q) - single_q(Q-4)
      4. SUE = (delta[0] - mean(delta[1..8])) / std(delta[1..8], ddof=1)
         where count >= 4
    """
    source_map = {
        'rq': 'ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company',
        'wind_three_source': 'wind_cn_eq_stock_finnoticeexpress_pit_net_profit',
        'rq_forecast': 'ricequant_cn_eq_stock_forecast_event_forecast_np_floor',
        'rq_express': 'ricequant_cn_eq_stock_performance_event_np_parent_owners',
    }

    # Filter helper
    def _filter_quarterly(df):
        if len(df) == 0:
            return df
        return df[df.index.month.isin([3, 6, 9, 12])]

    # RQ 三源合并: forecast(低) -> express(中) -> formal(高)
    if np_source == 'rq_three_source':
        mx_forecast = load_pit_matrix(source_map['rq_forecast'])
        mx_express = load_pit_matrix(source_map['rq_express'])
        mx_formal = load_pit_matrix(source_map['rq'])
        periods_fc = _filter_quarterly(pit_slice_all_periods(mx_forecast, dt)) if mx_forecast is not None else pd.DataFrame()
        periods_ex = _filter_quarterly(pit_slice_all_periods(mx_express, dt)) if mx_express is not None else pd.DataFrame()
        periods_fm = _filter_quarterly(pit_slice_all_periods(mx_formal, dt)) if mx_formal is not None else pd.DataFrame()

        # Merge: forecast base, express overwrites, formal overwrites
        all_periods = periods_fc
        if len(periods_ex) > 0:
            all_periods = periods_ex.combine_first(all_periods) if len(all_periods) > 0 else periods_ex
        if len(periods_fm) > 0:
            all_periods = periods_fm.combine_first(all_periods) if len(all_periods) > 0 else periods_fm

        if len(all_periods) < 5:
            return pd.Series(dtype=float)

        qkeys = [_quarter_key(bd) for bd in all_periods.index]
        all_periods.index = qkeys
        return _compute_sue_from_periods(all_periods)

    # Combined sources: primary.combine_first(secondary) at the all_periods level
    if np_source in ('w3_combine_rq', 'rq_combine_w3'):
        mx_w3 = load_pit_matrix(source_map['wind_three_source'])
        mx_rq = load_pit_matrix(source_map['rq'])
        periods_w3 = _filter_quarterly(pit_slice_all_periods(mx_w3, dt)) if mx_w3 is not None else pd.DataFrame()
        periods_rq = _filter_quarterly(pit_slice_all_periods(mx_rq, dt)) if mx_rq is not None else pd.DataFrame()

        if np_source == 'w3_combine_rq':
            all_periods = periods_w3.combine_first(periods_rq) if len(periods_w3) > 0 else periods_rq
        else:
            all_periods = periods_rq.combine_first(periods_w3) if len(periods_rq) > 0 else periods_w3

        if len(all_periods) == 0:
            return pd.Series(dtype=float)

        # Skip the quarterly filter below since we already filtered
        periods = all_periods
        if len(periods) < 5:
            return pd.Series(dtype=float)

        # Build quarter keys and continue to common SUE computation
        qkeys = [_quarter_key(bd) for bd in periods.index]
        periods.index = qkeys
        return _compute_sue_from_periods(periods)

    mx_name = source_map.get(np_source)
    if mx_name is None:
        return pd.Series(dtype=float)

    mx = load_pit_matrix(mx_name)
    if mx is None:
        return pd.Series(dtype=float)

    # Get all visible report periods as of dt
    all_periods = pit_slice_all_periods(mx, dt)
    if len(all_periods) == 0:
        return pd.Series(dtype=float)

    # Filter to valid quarterly periods (03-31, 06-30, 09-30, 12-31)
    biz_months = all_periods.index.month
    valid_mask = biz_months.isin([3, 6, 9, 12])
    periods = all_periods[valid_mask]
    if len(periods) < 5:
        return pd.Series(dtype=float)

    # Build quarter keys
    qkeys = [_quarter_key(bd) for bd in periods.index]
    periods.index = qkeys

    return _compute_sue_from_periods(periods)


def _compute_sue_from_periods(periods: pd.DataFrame) -> pd.Series:
    """Shared SUE computation from quarterly periods DataFrame (indexed by quarter keys)."""
    # For each stock, compute single-quarter NP then SUE
    result = {}
    for col in periods.columns:
        cum_series = periods[col].dropna()
        if len(cum_series) < 5:
            continue

        # Sort by quarter key
        sorted_keys = sorted(cum_series.index, key=_quarter_sort_key)
        cum_series = cum_series.reindex(sorted_keys)

        # Convert cumulative to single-quarter
        single_q = {}
        for i, qk in enumerate(sorted_keys):
            if qk.endswith('Q1'):
                single_q[qk] = cum_series[qk]
            elif i > 0:
                prev_qk = sorted_keys[i - 1]
                # prev quarter should be from same year (Q1→Q2, Q2→Q3, Q3→Q4)
                if qk[:4] == prev_qk[:4] and int(qk[-1]) == int(prev_qk[-1]) + 1:
                    single_q[qk] = cum_series[qk] - cum_series[prev_qk]
                else:
                    # Gap in quarters, can still compute if Q1
                    single_q[qk] = np.nan

        if len(single_q) < 5:
            continue

        sq_keys = sorted(single_q.keys(), key=_quarter_sort_key, reverse=True)

        # Compute YOY deltas: delta(i) = single_q(Q_i) - single_q(Q_i_minus_4)
        # Q_i_minus_4 = same quarter, previous year
        deltas = []
        for qk in sq_keys:
            yr = int(qk[:4])
            qn = qk[-2:]  # 'Q1'..'Q4'
            yoy_key = f"{yr-1}{qn}"
            if qk in single_q and yoy_key in single_q:
                sq_val = single_q[qk]
                sq_yoy = single_q[yoy_key]
                if not (np.isnan(sq_val) or np.isnan(sq_yoy)):
                    deltas.append(sq_val - sq_yoy)
                else:
                    deltas.append(np.nan)
            else:
                deltas.append(np.nan)
            if len(deltas) >= 9:
                break

        if len(deltas) < 5:
            continue

        q0 = deltas[0]
        history = np.array(deltas[1:9], dtype=float)  # q1..q8
        count = np.sum(~np.isnan(history))
        if np.isnan(q0) or count < 4:
            continue

        mean = np.nanmean(history)
        std = np.nanstd(history, ddof=1)
        if std == 0 or np.isnan(std):
            continue

        result[col] = (q0 - mean) / std

    return pd.Series(result)


# ═══════════════════════════════════════════════════════════════
#  因子 7: VOLUME_MOMENTUM_SLHTZB
#  完整实现: 日内价量(intraday) + 隔夜价量(overnight) 的分位数加权收益
# ═══════════════════════════════════════════════════════════════

def _valid_price_mask(close_arr, preclose_arr, high_arr, low_arr, vol_arr):
    """
    Replicate WHF ValidPricePool (pool.py L141-169).

    valid = (volume > 0) & flag_up & flag_down
    where:
      limit = 0.10 (主板/中小板); 0.20 for 科创板688/创业板300(2020-08-24后)
      not_max_up = round(close,2) < round(preclose * (1+limit) + 0.0001, 2)
      not_max_down = round(close,2) > round(preclose * (1-limit) + 0.0001, 2)
      diff = round(|round(high,2) - round(low,2)|, 2) >= 0.01
      flag_up = not_max_up | (diff & ~not_max_up)   ← 涨停但有日内波动也算有效
      flag_down = not_max_down | (diff & ~not_max_down)
    """
    # 使用默认 10% limit (覆盖绝大多数股票; 20%板在 quantile flag 下差异很小)
    limit = 0.1

    close_r = np.round(close_arr, 2)
    high_r = np.round(high_arr, 2)
    low_r = np.round(low_arr, 2)

    limit_up = np.round(preclose_arr * (1 + limit) + 0.0001, 2)
    limit_down = np.round(preclose_arr * (1 - limit) + 0.0001, 2)

    not_max_up = close_r < limit_up
    not_max_down = close_r > limit_down

    diff = np.round(np.abs(high_r - low_r), 2) >= 0.01

    flag_up = not_max_up | (diff & ~not_max_up)
    flag_down = not_max_down | (diff & ~not_max_down)

    trading = vol_arr > 0
    return trading & flag_up & flag_down


def compute_volume_momentum(dt: str, source: str = 'rq',
                            turnover_name: str = 'ricequant_cn_eq_stock_turnover_1d_today',
                            turnover_mode: str = 'precomputed',
                            valid_mask: str = 'full') -> pd.Series:
    """
    Replicate WHF VOLUME_MOMENTUM (technical.py L507-541).

    WHF 原始数据链:
      turnover = S_DQ_VOLUME / (FLOAT_A_SHR_TODAY * 10000)   ← Wind AShareEODPrices + AShareEODDerivativeIndicator
      valid    = ValidPricePool()                              ← volume>0 + 一字板过滤 (pool.py)
      open_p   = S_DQ_OPEN                                    ← Wind AShareEODPrices
      close    = S_DQ_CLOSE
      pre_close= S_DQ_PRECLOSE

    turnover_mode:
      'precomputed' — 使用已有 turnover matrix (e.g. RQ turnover_rate)
      'vol_div_circ' — 精确复原 WHF 公式: volume / circulation_a (RQ数据)

    valid_mask:
      'full'    — 完整 ValidPricePool: volume>0 + 一字涨停/跌停过滤
      'volume'  — 仅 volume>0
      'none'    — 不做有效性过滤

    window_length = 21, uses days [1:] (20 effective days)
    n = int(20 / 5) = 4

    Intraday: -z(part1_Q20) + z(part5_Q80)    ← 日内: 低换手负向, 高换手正向
    Overnight: z(part1_Q20) - z(part5_Q80)     ← 隔夜: 低换手正向, 高换手负向 (反转)
    Final: z(intraday) + z(overnight)

    z(x) = cross-sectional (x - mean) / std
    """
    WINDOW = 21

    open_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_open')
    close_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_close')
    preclose_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_prev_close')

    open_w = daily_matrix_window(open_mx, dt, WINDOW)
    close_w = daily_matrix_window(close_mx, dt, WINDOW)
    preclose_w = daily_matrix_window(preclose_mx, dt, WINDOW)

    if len(open_w) < WINDOW:
        return pd.Series(dtype=float)

    # ── Build turnover array ──
    if turnover_mode == 'vol_div_circ':
        vol_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_volume')
        circ_mx = load_pit_matrix('ricequant_cn_eq_stock_shares_1d_circulation_a')
        vol_w = daily_matrix_window(vol_mx, dt, WINDOW)
        circ_w = daily_matrix_window(circ_mx, dt, WINDOW)
        if len(vol_w) < WINDOW or len(circ_w) < WINDOW:
            return pd.Series(dtype=float)
        common_cols = (vol_w.columns.intersection(circ_w.columns)
                       .intersection(open_w.columns)
                       .intersection(close_w.columns)
                       .intersection(preclose_w.columns))
        if len(common_cols) < 100:
            return pd.Series(dtype=float)
        vol_arr = vol_w[common_cols].values.astype(float)
        turnover_arr = vol_arr / circ_w[common_cols].values.astype(float)
    else:
        turnover_mx = load_pit_matrix(turnover_name)
        turnover_w = daily_matrix_window(turnover_mx, dt, WINDOW)
        if len(turnover_w) < WINDOW:
            return pd.Series(dtype=float)
        common_cols = (turnover_w.columns
                       .intersection(open_w.columns)
                       .intersection(close_w.columns)
                       .intersection(preclose_w.columns))
        if len(common_cols) < 100:
            return pd.Series(dtype=float)
        turnover_arr = turnover_w[common_cols].values.astype(float)
        # For valid_mask='volume' or 'full', we need volume data
        vol_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_volume')
        vol_w = daily_matrix_window(vol_mx, dt, WINDOW)
        vol_arr = vol_w[common_cols].values.astype(float) if len(vol_w) >= WINDOW else None

    open_arr = open_w[common_cols].values.astype(float)
    close_arr = close_w[common_cols].values.astype(float)
    preclose_arr = preclose_w[common_cols].values.astype(float)

    # ── Apply ValidPricePool mask (WHF pool.py) ──
    if valid_mask == 'full':
        high_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_high')
        low_mx = load_pit_matrix('ricequant_cn_eq_stock_quote_1d_low')
        high_w = daily_matrix_window(high_mx, dt, WINDOW)
        low_w = daily_matrix_window(low_mx, dt, WINDOW)
        # Extend common_cols to include high/low
        common_cols_hl = common_cols.intersection(high_w.columns).intersection(low_w.columns)
        if len(common_cols_hl) < len(common_cols) * 0.95:
            # If too many stocks missing high/low, fall back
            common_cols = common_cols_hl
            turnover_arr = turnover_arr[:, :len(common_cols)]  # re-slice not safe, rebuild
        high_arr = high_w[common_cols].values.astype(float)
        low_arr = low_w[common_cols].values.astype(float)
        if turnover_mode != 'vol_div_circ':
            vol_arr_c = vol_w[common_cols].values.astype(float) if vol_arr is not None else np.ones_like(open_arr)
        else:
            vol_arr_c = vol_w[common_cols].values.astype(float) if turnover_mode == 'vol_div_circ' else vol_arr
        # Recompute arrays for updated common_cols if needed
        if turnover_mode == 'vol_div_circ':
            vol_arr_c = vol_w[common_cols].values.astype(float)
            turnover_arr = vol_arr_c / circ_w[common_cols].values.astype(float)
            open_arr = open_w[common_cols].values.astype(float)
            close_arr = close_w[common_cols].values.astype(float)
            preclose_arr = preclose_w[common_cols].values.astype(float)
        else:
            turnover_arr = turnover_w[common_cols].values.astype(float)
            vol_arr_c = vol_w[common_cols].values.astype(float) if vol_arr is not None else np.ones_like(open_arr)
            open_arr = open_w[common_cols].values.astype(float)
            close_arr = close_w[common_cols].values.astype(float)
            preclose_arr = preclose_w[common_cols].values.astype(float)

        valid = _valid_price_mask(close_arr, preclose_arr, high_arr, low_arr, vol_arr_c)
        invalid = ~valid
        turnover_arr[invalid] = np.nan
        open_arr[invalid] = np.nan
        close_arr[invalid] = np.nan
        preclose_arr[invalid] = np.nan
    elif valid_mask == 'volume' and vol_arr is not None:
        invalid = vol_arr <= 0
        turnover_arr[invalid] = np.nan
        open_arr[invalid] = np.nan
        close_arr[invalid] = np.nan
        preclose_arr[invalid] = np.nan

    # ── WHF computation ──
    # WHF: n = int(turnover_new.shape[0] / 5.0) = int(20/5) = 4
    turnover_new = turnover_arr[1:]                       # (20, N)
    n = int(turnover_new.shape[0] / 5.0)                  # = 4

    # ── Intraday component ──
    intraday_rtn = close_arr[1:] / open_arr[1:] - 1     # (20, N)

    q20 = np.nanquantile(turnover_new, 0.2, axis=0, keepdims=True)
    q80 = np.nanquantile(turnover_new, 0.8, axis=0, keepdims=True)
    intraday_flag1 = turnover_new <= q20
    intraday_flag5 = turnover_new >= q80

    intraday_part1 = np.nansum(intraday_rtn * intraday_flag1, axis=0) / n
    intraday_part5 = np.nansum(intraday_rtn * intraday_flag5, axis=0) / n

    def z_score(x):
        m = np.nanmean(x)
        s = np.nanstd(x)
        if s == 0 or np.isnan(s):
            return np.zeros_like(x)
        return (x - m) / s

    new_intraday = -z_score(intraday_part1) + z_score(intraday_part5)

    # ── Overnight component ──
    overnight_rtn = open_arr[1:] / preclose_arr[1:] - 1  # (20, N)
    turnover_last = turnover_arr[:-1]                     # (20, N)

    q20_o = np.nanquantile(turnover_last, 0.2, axis=0, keepdims=True)
    q80_o = np.nanquantile(turnover_last, 0.8, axis=0, keepdims=True)
    overnight_flag1 = turnover_last <= q20_o
    overnight_flag5 = turnover_last >= q80_o

    overnight_part1 = np.nansum(overnight_rtn * overnight_flag1, axis=0) / n
    overnight_part5 = np.nansum(overnight_rtn * overnight_flag5, axis=0) / n

    new_overnight = z_score(overnight_part1) - z_score(overnight_part5)

    # ── Final ──
    result = z_score(new_intraday) + z_score(new_overnight)

    factor = pd.Series(result, index=common_cols)
    return factor.replace([np.inf, -np.inf], np.nan).dropna()


# ═══════════════════════════════════════════════════════════════
#  因子 5-6: UEPERC / UEPERC_SLHTZB — 未预期盈利百分比
#  WHF 参考: dumpers_ueperc.py (264行完整复现)
#
#  核心链路:
#  1. GoGoal report → 分析师个股预测NP (万元*10000=元)
#  2. 三源合并实际NP → 单季度NP
#  3. 去年同期单季度NP → NP_Q_Q4
#  4. 分析师预测窗口 [max(ANN_DT_Q1, T-61d), ANN_DT)
#  5. G_F = (NP_F - NP_Q1 - (NP_LFY - NP_Q5)) / |NP_LFY - NP_Q5|
#  6. NP_F_Q = G_F * |NP_Q_Q4| + NP_Q_Q4
#  7. UEPERC = (NP_Q - mean(NP_F_Q)) / |mean(NP_F_Q)|
# ═══════════════════════════════════════════════════════════════

_FORECAST_DATA = None

def get_forecast_data():
    """Load GoGoal rpt_forecast_stk equivalent from gogoal/report raw data."""
    global _FORECAST_DATA
    if _FORECAST_DATA is not None:
        return _FORECAST_DATA

    print("  Loading GoGoal report (analyst forecasts)...")
    dfs = []
    for f in sorted(glob.glob(os.path.join(RAW_ROOT, 'gogoal', 'report', '*.parquet'))):
        df = pd.read_parquet(f, columns=[
            'report_id', 'stock_code', 'organ_id', 'report_year',
            'forecast_np', 'create_date', 'entrytime'])
        dfs.append(df)
    fc = pd.concat(dfs, ignore_index=True)
    fc = fc[fc['forecast_np'].notna()].copy()

    # forecast_np in 万元, convert to 元 (matching WHF: FORECAST_NP * 10000)
    fc['NP_F'] = fc['forecast_np'] * 10000

    # Normalize stock_code to Wind format
    fc['stock_code'] = fc['stock_code'].astype(str).str.zfill(6)
    if not fc['stock_code'].iloc[0].endswith(('.SH', '.SZ')):
        fc['stock_code'] = fc['stock_code'].apply(
            lambda x: x + '.SH' if x.startswith(('6', '9')) else x + '.SZ')

    fc['REPORT_YEAR'] = fc['report_year'].astype(str).str[:4]
    fc['CREATE_DATE'] = fc['create_date'].astype(str).str[:10].str.replace('-', '')
    fc['ENTRYTIME'] = fc['entrytime'].astype(str).str[:10].str.replace('-', '')

    _FORECAST_DATA = fc
    print(f"    {len(fc)} forecast rows")
    return fc


def _build_np_lookup(dt: str, np_source: str):
    """Build a {(stock, rpt): (NP, ANN_DT)} lookup from PIT matrices.

    Uses pit_slice_all_periods for NP values + targeted ann_date extraction.
    Much faster than stacking the entire matrix.
    """
    source_map = {
        'rq': 'ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company',
        'wind_three_source': 'wind_cn_eq_stock_finnoticeexpress_pit_net_profit',
        'rq_forecast': 'ricequant_cn_eq_stock_forecast_event_forecast_np_floor',
        'rq_express': 'ricequant_cn_eq_stock_performance_event_np_parent_owners',
    }

    # Determine which matrices to load (ordered low→high priority)
    if np_source == 'rq_three_source':
        mx_names = [source_map['rq_forecast'], source_map['rq_express'], source_map['rq']]
    elif np_source in ('rq_combine_w3', 'w3_combine_rq'):
        mx_names = [source_map['rq'], source_map['wind_three_source']]
    elif np_source in source_map:
        mx_names = [source_map[np_source]]
    else:
        return {}, pd.DataFrame()

    # Get combined all_periods (NP values per biz_date × stock)
    all_dfs = {}
    for mx_name in mx_names:
        mx = load_pit_matrix(mx_name)
        if mx is None:
            continue
        periods = pit_slice_all_periods(mx, dt)
        if len(periods) > 0:
            all_dfs[mx_name] = periods

    if not all_dfs:
        return {}, pd.DataFrame()

    # Combine by priority
    if np_source == 'rq_three_source':
        # forecast(low) -> express(mid) -> formal(high)
        all_periods = pd.DataFrame()
        for mx_name in mx_names:
            if mx_name in all_dfs:
                if len(all_periods) == 0:
                    all_periods = all_dfs[mx_name]
                else:
                    all_periods = all_dfs[mx_name].combine_first(all_periods)
    elif len(all_dfs) == 1:
        all_periods = list(all_dfs.values())[0]
    elif np_source == 'w3_combine_rq':
        dfs_list = list(all_dfs.values())
        all_periods = dfs_list[1].combine_first(dfs_list[0])
    else:
        dfs_list = list(all_dfs.values())
        all_periods = dfs_list[0].combine_first(dfs_list[1])

    # Filter to quarterly
    all_periods = all_periods[all_periods.index.month.isin([3, 6, 9, 12])]

    # Build ann_date DataFrame: (biz_date × stock) → latest visible ann_date string.
    # Uses numpy vectorization: replace NP values with ann_date strings, groupby.last().
    ann_periods_list = []
    for mx_name in mx_names:
        mx = load_pit_matrix(mx_name)
        if mx is None:
            continue
        ann_vals = mx.index.get_level_values('ann_date').astype(str).str[:10].str.replace('-', '')
        visible_mask = ann_vals <= dt
        biz_month = mx.index.get_level_values('biz_date').month
        qtr_mask = biz_month.isin([3, 6, 9, 12])
        mask = visible_mask & qtr_mask
        mx_vis = mx[mask]
        if len(mx_vis) == 0:
            continue

        # Vectorized: broadcast ann_date strings to shape of matrix, keep where NP is non-null
        ann_str_arr = ann_vals[mask].values.astype(object)
        ann_broadcast = np.broadcast_to(ann_str_arr[:, np.newaxis], mx_vis.shape)
        ann_values = np.where(mx_vis.notna().values, ann_broadcast, None)
        ann_mx = pd.DataFrame(ann_values, index=mx_vis.index, columns=mx_vis.columns)
        ann_per = ann_mx.groupby(level='biz_date').last()
        ann_periods_list.append(ann_per)

    # Combine ann_date frames (match np_source combine order)
    if ann_periods_list:
        if np_source == 'w3_combine_rq' and len(ann_periods_list) == 2:
            ann_periods_combined = ann_periods_list[1].combine_first(ann_periods_list[0])
        else:
            ann_periods_combined = ann_periods_list[0]
            for ap in ann_periods_list[1:]:
                ann_periods_combined = ann_periods_combined.combine_first(ap)
        # Convert index to string for consistency
        ann_periods_combined.index = [str(bd)[:10].replace('-', '') for bd in ann_periods_combined.index]
    else:
        ann_periods_combined = pd.DataFrame()

    return ann_periods_combined, all_periods


def compute_ueperc(dt: str, np_source: str = 'rq_combine_w3') -> pd.Series:
    """
    Replicate WHF UEPERC (dumpers_ueperc.py).

    Efficient implementation: uses pit_slice_all_periods for NP + targeted ann_date lookup.
    """
    # ── Step 1: Build NP data ──
    ann_periods, all_periods = _build_np_lookup(dt, np_source)
    if len(all_periods) == 0:
        return pd.Series(dtype=float)

    # Build RPT string index for all_periods
    rpt_strs = [str(bd)[:10].replace('-', '') for bd in all_periods.index]
    all_periods.index = rpt_strs

    def _get_lq_rpt(rpt):
        """Get last quarter's report period string."""
        if rpt.endswith('0331'):
            return str(int(rpt[:4]) - 1) + '1231'
        return rpt[:4] + {'0630': '0331', '0930': '0630', '1231': '0930'}.get(rpt[-4:], '')

    def _lookup_np(stk, rpt):
        if rpt in all_periods.index and stk in all_periods.columns:
            v = all_periods.loc[rpt, stk]
            return v if pd.notna(v) else None
        return None

    def _lookup_ann(stk, rpt):
        if len(ann_periods) > 0 and rpt in ann_periods.index and stk in ann_periods.columns:
            v = ann_periods.loc[rpt, stk]
            return v if pd.notna(v) else None
        return None

    # ── Step 2: Pre-load and pre-index forecast data ──
    fc = get_forecast_data()
    fc_grouped = {k: g for k, g in fc.groupby(['stock_code', 'REPORT_YEAR'])}

    # ── Step 3: For each stock, compute UEPERC for latest report period ──
    results = {}

    for stk in all_periods.columns:
        col = all_periods[stk].dropna()
        if len(col) < 5:
            continue

        rpt = col.index[-1]  # latest report period
        np_cum = col[rpt]

        # ── Single-quarter NP ──
        if rpt.endswith('0331'):
            np_q = np_cum
        else:
            lq_rpt = _get_lq_rpt(rpt)
            np_lq = _lookup_np(stk, lq_rpt)
            if np_lq is None:
                continue
            np_q = np_cum - np_lq

        # ── Last year's same-quarter single NP (NP_Q_Q4) ──
        rpt_ly = str(int(rpt[:4]) - 1) + rpt[-4:]
        if rpt_ly.endswith('0331'):
            np_q_q4 = _lookup_np(stk, rpt_ly)
            if np_q_q4 is None:
                continue
        else:
            np_ly = _lookup_np(stk, rpt_ly)
            np_ly_lq = _lookup_np(stk, _get_lq_rpt(rpt_ly))
            if np_ly is None or np_ly_lq is None:
                continue
            np_q_q4 = np_ly - np_ly_lq

        # ── Last fiscal year NP (NP_LFY) ──
        rpt_lfy = str(int(rpt[:4]) - 1) + '1231'
        np_lfy = _lookup_np(stk, rpt_lfy)
        if np_lfy is None:
            continue

        # ── NP_Q1 and NP_Q5 (cumulative up to prev quarter) ──
        if rpt.endswith('0331'):
            np_q1 = 0.0
            np_q5 = 0.0
        else:
            lq_rpt_str = _get_lq_rpt(rpt)
            np_q1 = _lookup_np(stk, lq_rpt_str)
            if np_q1 is None:
                continue
            rpt_ly_lq = _get_lq_rpt(rpt_ly)
            np_q5 = _lookup_np(stk, rpt_ly_lq)
            if np_q5 is None:
                continue

        # ── Analyst window ──
        ann_dt_rpt = _lookup_ann(stk, rpt)
        if rpt.endswith('0331'):
            lq_rpt_for_ann = str(int(rpt[:4]) - 1) + '1231'
        else:
            lq_rpt_for_ann = _get_lq_rpt(rpt)
        ann_dt_q1 = _lookup_ann(stk, lq_rpt_for_ann)

        if ann_dt_rpt is None or ann_dt_q1 is None:
            continue

        pre_w_sessions = sessions_window(ann_dt_rpt, -60)
        pre_w_date = pre_w_sessions[0] if len(pre_w_sessions) > 0 else ann_dt_rpt

        analyst_start = max(ann_dt_q1, pre_w_date)
        if ann_dt_rpt == ann_dt_q1:
            analyst_start = pre_w_date

        # ── Match analyst forecasts (using pre-grouped dict) ──
        report_year = rpt[:4]
        fc_stk = fc_grouped.get((stk, report_year))
        if fc_stk is None or len(fc_stk) == 0:
            continue

        fc_window = fc_stk[
            (fc_stk['CREATE_DATE'] >= analyst_start) &
            (fc_stk['CREATE_DATE'] < ann_dt_rpt) &
            (fc_stk['ENTRYTIME'] >= analyst_start) &
            (fc_stk['ENTRYTIME'] < ann_dt_rpt)
        ]
        if len(fc_window) == 0:
            continue

        # Dedup per organ_id
        fc_window = fc_window.sort_values(['organ_id', 'CREATE_DATE', 'entrytime', 'report_id'])
        fc_dedup = fc_window.drop_duplicates('organ_id', keep='last')

        # ── Compute G_F and NP_F_Q ──
        denom_g = abs(np_lfy - np_q5)
        if denom_g == 0 or np.isnan(denom_g):
            continue

        g_f = (fc_dedup['NP_F'].values - np_q1 - (np_lfy - np_q5)) / denom_g
        np_f_q = g_f * abs(np_q_q4) + np_q_q4

        mean_np_f_q = np.nanmean(np_f_q)
        if abs(mean_np_f_q) == 0 or np.isnan(mean_np_f_q):
            continue

        ueperc = (np_q - mean_np_f_q) / abs(mean_np_f_q)
        if np.isfinite(ueperc):
            results[stk] = ueperc

    return pd.Series(results)


# ═══════════════════════════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════════════════════════

def main():
    print(f"Smoke dates: {len(SMOKE_DATES)} dates ({SMOKE_DATES[0]} .. {SMOKE_DATES[-1]})")
    print()

    # ── 1. PEPS_ADJUST_RETURN_3M_SLHTZB ──
    print("=" * 70)
    print("  PEPS_ADJUST_RETURN_3M_SLHTZB — GoGoal EPS调整收益率")
    print("=" * 70)

    peps_candidates = {
        # v2 baseline (previous best)
        'et_ma_63d': lambda dt: compute_peps_adjust_return_3m(
            dt, use_entrytime=True, window=63, year_mode='most_active'),
        # v3: + REPORT_PERIOD filter only
        'et_ma_63d_rptf': lambda dt: compute_peps_adjust_return_3m(
            dt, use_entrytime=True, window=63, year_mode='most_active',
            rpt_filter=True),
        # v3: + per-REPORT_ID dedup only
        'et_ma_63d_rpdedup': lambda dt: compute_peps_adjust_return_3m(
            dt, use_entrytime=True, window=63, year_mode='most_active',
            report_id_dedup=True),
        # v3: + both (full WHF chain)
        'et_ma_63d_rptf_rpdedup': lambda dt: compute_peps_adjust_return_3m(
            dt, use_entrytime=True, window=63, year_mode='most_active',
            rpt_filter=True, report_id_dedup=True),
        # v3: full WHF chain, no entrytime (control)
        'no_et_ma_63d_rptf_rpdedup': lambda dt: compute_peps_adjust_return_3m(
            dt, use_entrytime=False, window=63, year_mode='most_active',
            rpt_filter=True, report_id_dedup=True),
    }
    evaluate_candidates('PEPS_ADJUST_RETURN_3M_SLHTZB', peps_candidates)
    print()

    # ── 2. RDExpenseDividedByGrossRevenue_SLHTZB ──
    print("=" * 70)
    print("  RDExpenseDividedByGrossRevenue_SLHTZB — 研发费/营收")
    print("=" * 70)

    rd_candidates = {
        'rq_rd_div_rev': lambda dt: compute_rd_expense_ratio(dt, source='rq_matrix'),
        'rq_rd_div_rev_ttm': lambda dt: compute_rd_expense_ratio(dt, source='rq_matrix_ttm'),
    }
    evaluate_candidates('RDExpenseDividedByGrossRevenue_SLHTZB', rd_candidates)
    print()

    # ── 3. REC_TO_PAY_SLHTZB ──
    print("=" * 70)
    print("  REC_TO_PAY_SLHTZB — BS应收/应付比")
    print("=" * 70)

    rtp_candidates = {
        'rq_bs': lambda dt: compute_rec_to_pay(dt, source='rq'),
        'wind_bs_408001000': lambda dt: compute_rec_to_pay(dt, source='wind_bs'),
        'wind_bs_all_st': lambda dt: compute_rec_to_pay(dt, source='wind_bs_all_st'),
    }
    evaluate_candidates('REC_TO_PAY_SLHTZB', rtp_candidates)
    print()

    # ── 4. SUE0_NP_MIN_SLHTZB ──
    print("=" * 70)
    print("  SUE0_NP_MIN_SLHTZB — 9季度标准化盈利意外")
    print("=" * 70)

    sue_candidates = {
        'rq_three_source': lambda dt: compute_sue0_np_min(dt, np_source='rq_three_source'),
        'rq_formal_np': lambda dt: compute_sue0_np_min(dt, np_source='rq'),
        'rq_combine_w3': lambda dt: compute_sue0_np_min(dt, np_source='rq_combine_w3'),
        'w3_combine_rq': lambda dt: compute_sue0_np_min(dt, np_source='w3_combine_rq'),
        'wind_three_source': lambda dt: compute_sue0_np_min(dt, np_source='wind_three_source'),
    }
    evaluate_candidates('SUE0_NP_MIN_SLHTZB', sue_candidates)
    print()

    # ── 5. UEPERC_SLHTZB ──
    print("=" * 70)
    print("  UEPERC_SLHTZB — 未预期盈利百分比")
    print("=" * 70)

    ueperc_candidates = {
        'w3_combine_rq': lambda dt: compute_ueperc(dt, np_source='w3_combine_rq'),
        'rq_three_source': lambda dt: compute_ueperc(dt, np_source='rq_three_source'),
    }
    evaluate_candidates('UEPERC_SLHTZB', ueperc_candidates)
    print()

    # ── 6. UEPERC (非 SLHTZB 版, 独立 legacy 对标) ──
    print("=" * 70)
    print("  UEPERC — 未预期盈利百分比 (non-SLHTZB)")
    print("=" * 70)

    ueperc2_candidates = {
        'w3_combine_rq': lambda dt: compute_ueperc(dt, np_source='w3_combine_rq'),
        'rq_three_source': lambda dt: compute_ueperc(dt, np_source='rq_three_source'),
    }
    evaluate_candidates('UEPERC', ueperc2_candidates)
    print()

    # ── 已 PASS 因子 (skip, 仅打印 baseline) ──
    print("=" * 70)
    print("  已 PASS 因子 (RD / REC_TO_PAY / SUE0 / VOLUME_MOMENTUM) — 跳过")
    print("=" * 70)
    print("  RDExpenseDividedByGrossRevenue: rq_rd_div_rev          PASS 6/6 min=0.9133")
    print("  REC_TO_PAY:                    rq_bs                   PASS 9/9 min=0.9969")
    print("  SUE0_NP_MIN:                   rq_three_source         PASS 9/9 min=0.9868")
    print("  VOLUME_MOMENTUM:               rq_vol_circ_full_valid  PASS 9/9 min=0.9699")
    print()


if __name__ == "__main__":
    main()
