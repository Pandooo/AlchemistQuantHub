"""
FAST 因子合并语义诊断脚本

对比 AQH 当前 _fast_source_frame() 输出与旧 WHF smoke 锚点，
定位 D1 (三级合并优先级) / D2 (raw/Adjusted 交叉) / D3 (缩放) 的贡献权重。

诊断策略：
1. 加载 3 个 FAST 源 matrix (正式, 快报, 预告)
2. 用当前 AQH 逻辑 (_concat_fast_frames + _last_visible_by_biz) 合并
3. 对选定 smoke 日期，逐股对比 EP_Q_FAST 因子值与 smoke 锚点
4. 按股票归因：哪些股票差异来自不同源的覆盖逻辑
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.data.adapter import MatrixAdapter

TRANS_ROOT = Path.home() / "Downloads/trans"
SMOKE_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_FAST_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
M_FAST_NOTICE_NP = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"
M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
M_CLOSE_RAW = "ricequant_cn_eq_stock_quote_1d_close"
M_SHARES_TOTAL = "ricequant_cn_eq_stock_shares_1d_total"


def _wind_to_rq(sym: str) -> str:
    """Convert Wind symbol (000001.SZ) to RQ symbol (000001.XSHE)."""
    if "." not in sym:
        return sym
    code, suffix = sym.rsplit(".", 1)
    mapping = {"SZ": "XSHE", "SH": "XSHG"}
    return f"{code}.{mapping.get(suffix, suffix)}"


def load_smoke_series(factor_code: str, date_str: str, scope: str = "n_raw") -> pd.Series:
    path = TRANS_ROOT / f"{factor_code}" / scope / f"{date_str}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, index_col=0)
    s = df.iloc[:, 0].astype("float64")
    s.index = s.index.map(_wind_to_rq)
    return s


def load_matrix_pit(name: str, T: str) -> pd.DataFrame:
    adapter = MatrixAdapter()
    return adapter.get_matrix(name, T=pd.Timestamp(T))


def diagnose_fast_merge_one_date(date_str: str):
    T = pd.Timestamp(date_str)

    formal = load_matrix_pit(M_NP_PARENT_Q, date_str)
    express = load_matrix_pit(M_FAST_EXPRESS_NP, date_str)
    notice = load_matrix_pit(M_FAST_NOTICE_NP, date_str)

    info = {}

    all_symbols = set()
    for src_name, src_df in [("formal", formal), ("express", express), ("notice", notice)]:
        if not src_df.empty:
            all_symbols.update(src_df.columns.tolist())
            info[f"{src_name}_n_symbols"] = len(src_df.columns)
            info[f"{src_name}_n_biz_dates"] = src_df.index.nunique() if not isinstance(src_df.index, pd.MultiIndex) else src_df.index.get_level_values("biz_date").nunique()
        else:
            info[f"{src_name}_n_symbols"] = 0

    for src_name, src_df in [("formal", formal), ("express", express), ("notice", notice)]:
        if src_df.empty:
            continue
        last_by_biz = _last_visible_by_biz(src_df)
        if not last_by_biz.empty:
            latest_biz = last_by_biz.index[-1]
            info[f"{src_name}_latest_biz"] = str(latest_biz.date()) if hasattr(latest_biz, "date") else str(latest_biz)

    smoke_ep = load_smoke_series("EP_Q_FAST_SLHTZB", date_str)
    if smoke_ep.empty:
        return info, pd.DataFrame()

    info["smoke_n_symbols"] = len(smoke_ep)
    info["smoke_n_finite"] = int(smoke_ep.notna().sum())

    return info, smoke_ep


def _last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    """Reproduce AQH logic."""
    if frame.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        return frame.apply(pd.to_numeric, errors="coerce").astype("float64")
    numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index(kind="mergesort")
    filled = numeric.groupby(level="biz_date", sort=True).ffill()
    last = filled.groupby(level="biz_date", sort=True).tail(1)
    if last.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    out = last.copy()
    out.index = pd.DatetimeIndex(out.index.get_level_values("biz_date"))
    out = out.sort_index()
    return out


def _concat_fast_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    """Reproduce AQH logic."""
    valid = [f for f in frames if f is not None and not f.empty]
    if not valid:
        return pd.DataFrame(dtype="float64")
    columns = []
    seen = set()
    normalized = []
    for f in valid:
        for col in f.columns:
            if col not in seen:
                columns.append(col)
                seen.add(col)
        numeric = f.apply(pd.to_numeric, errors="coerce").astype("float64")
        numeric = numeric.dropna(axis=1, how="all")
        if not numeric.empty:
            normalized.append(numeric)
    if not normalized:
        return pd.DataFrame(columns=columns, dtype="float64")
    return pd.concat(normalized, axis=0).sort_index(kind="mergesort").reindex(columns=columns)


def _nth_latest(frame: pd.DataFrame, n: int = 0):
    values = {}
    dates = {}
    for col in frame.columns:
        series = frame[col].dropna()
        if len(series) > n:
            values[col] = float(series.iloc[-1 - n])
            dates[col] = pd.Timestamp(series.index[-1 - n])
        else:
            values[col] = np.nan
            dates[col] = pd.NaT
    return pd.Series(values, dtype="float64"), pd.Series(dates)


def _calc_data_q(frame: pd.DataFrame) -> pd.Series:
    q0, report_dates = _nth_latest(frame, 0)
    q1, _ = _nth_latest(frame, 1)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    return out


def run_diagnostic():
    print("=" * 80)
    print("FAST 因子合并语义诊断 — EP_Q_FAST 因子级对比")
    print("=" * 80)

    results = []

    for date_str in SMOKE_DATES:
        print(f"\n--- {date_str} ---")

        formal = load_matrix_pit(M_NP_PARENT_Q, date_str)
        express = load_matrix_pit(M_FAST_EXPRESS_NP, date_str)
        notice = load_matrix_pit(M_FAST_NOTICE_NP, date_str)

        print(f"  formal: {formal.shape}, express: {express.shape}, notice: {notice.shape}")

        merged = _last_visible_by_biz(
            _concat_fast_frames(formal, express, notice)
        )
        print(f"  merged biz_dates: {merged.shape}")

        if merged.empty:
            print("  [SKIP] merged empty")
            continue

        aqh_data_q = _calc_data_q(merged)

        try:
            close_df = load_matrix_pit(M_CLOSE_RAW, date_str)
            shares_df = load_matrix_pit(M_SHARES_TOTAL, date_str)
        except Exception as e:
            print(f"  [SKIP] tvalue load error: {e}")
            continue

        if close_df.empty or shares_df.empty:
            print("  [SKIP] empty close/shares")
            continue

        close_s = close_df.iloc[-1]
        shares_s = shares_df.iloc[-1]
        tvalue = close_s * shares_s

        common = aqh_data_q.index.intersection(tvalue.index)
        aqh_ep = aqh_data_q.reindex(common) / tvalue.reindex(common)
        aqh_ep = aqh_ep.replace([np.inf, -np.inf], np.nan)

        smoke = load_smoke_series("EP_Q_FAST_SLHTZB", date_str)
        if smoke.empty:
            print("  [SKIP] no smoke")
            continue

        smoke.index = [str(x) for x in smoke.index]
        aqh_ep.index = [str(x) for x in aqh_ep.index]

        common_idx = aqh_ep.dropna().index.intersection(smoke.dropna().index)
        if len(common_idx) == 0:
            print("  [SKIP] no common finite symbols")
            continue

        a = aqh_ep.reindex(common_idx)
        s = smoke.reindex(common_idx)
        corr = a.corr(s)

        abs_diff = (a - s).abs()

        n_exact = int((abs_diff < 1e-8).sum())
        n_close = int((abs_diff < 1e-4).sum())
        n_far = int((abs_diff >= 1e-4).sum())
        print(f"  common finite: {len(common_idx)}, corr: {corr:.6f}")
        print(f"  exact(<1e-8): {n_exact}, close(<1e-4): {n_close}, far(>=1e-4): {n_far}")

        if n_far > 0 and n_far <= 20:
            far_syms = abs_diff[abs_diff >= 1e-4].nlargest(5)
            for sym in far_syms.index:
                in_f = "F" if (not formal.empty and sym in formal.columns) else "-"
                in_e = "E" if (not express.empty and sym in express.columns) else "-"
                in_n = "N" if (not notice.empty and sym in notice.columns) else "-"

                formal_only = _last_visible_by_biz(formal)
                dq_formal = _calc_data_q(formal_only) if not formal_only.empty else pd.Series(dtype="float64")

                formal_val = float(dq_formal.get(sym, np.nan)) if sym in dq_formal.index else np.nan
                merged_val = float(aqh_data_q.get(sym, np.nan))

                print(f"    {sym}: aqh={a[sym]:.6e} smoke={s[sym]:.6e} [{in_f}{in_e}{in_n}] formal_dq={formal_val:.2e} merged_dq={merged_val:.2e}")

        results.append({
            "date": date_str,
            "n_common": len(common_idx),
            "corr": round(corr, 6),
            "n_exact": n_exact,
            "n_close": n_close,
            "n_far": n_far,
        })

    if results:
        df = pd.DataFrame(results)
        print("\n" + "=" * 80)
        print("Summary across 20 smoke dates:")
        print(df.to_string(index=False))
        print(f"\nMin corr: {df['corr'].min():.6f}")
        print(f"Median corr: {df['corr'].median():.6f}")
        print(f"Gate threshold: 0.90")
        print(f"Dates below 0.90: {(df['corr'] < 0.90).sum()}")

    return results


if __name__ == "__main__":
    run_diagnostic()
