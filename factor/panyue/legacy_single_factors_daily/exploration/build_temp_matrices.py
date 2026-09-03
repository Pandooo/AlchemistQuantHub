#!/usr/bin/env python3
"""Owner-maintained temp matrices for legacy_single_factors_daily.

Temp matrices are rebuilt from raw/matrix inputs before score calculation when
the selected factor needs them.  They stay outside the base matrix pipeline and
are safe to delete because this script can rebuild them deterministically.
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件维护 owner temp matrix 的水位与重建。"
    " 核心 matrix 由 data.pipeline.sources.ricequant 维护，本脚本仅构建辅助 temp matrix。"
    " 消费必须经 MatrixAdapter，写入必须经 MatrixBuilder，新增 temp 名必须遵守 "
    "temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 标准化后将 rebuild_hint 迁移到 standard factor owner 入口。

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from pandas.tseries.offsets import MonthEnd, QuarterEnd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.data.adapter.symbol_normalize import normalize_symbol  # noqa: E402
from quant_core.data.matrix import MatrixAdapter  # noqa: E402
from quant_core.data.matrix import MatrixBuilder  # noqa: E402


OWNER_CODE = "legacy_single_factors_daily"
NP_ADJUST_MATRIX = "temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate"
FUND_MKTCAP_CHG_MATRIX = "temp_gild_cn_fund_portfolio_q_top10_holding_mktcap_chg"
STATIC_SW1_MATRIX = "temp_ricequant_cn_eq_stock_industry_1d_sw1_static_firstindustrycode"
UEPERC_MATRIX = "temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise"
ROE_TTM_MATRIX = "ricequant_cn_eq_stock_profit_1d_roe_ttm"
ROE_Q_MATRIX = "ricequant_cn_eq_stock_profit_1d_roe_q"
ROA_Q_MATRIX = "ricequant_cn_eq_stock_profit_1d_roa_q"
ROA_TTM_MATRIX = "ricequant_cn_eq_stock_profit_1d_roa_ttm"
ROIC_Q_MATRIX = "ricequant_cn_eq_stock_profit_1d_roic_q"
ROIC_TTM_MATRIX = "ricequant_cn_eq_stock_profit_1d_roic_ttm"
TEMP_FACTOR_MAP = {
    "NP_ADJUST": (NP_ADJUST_MATRIX,),
    "FUND_MKTCAP_CHG": (FUND_MKTCAP_CHG_MATRIX,),
    "UEPERC": (UEPERC_MATRIX,),
}
# Factors that consume the precomputed ROE_TTM matrix (directly or via _F_ROE_TTM).
# PB_ROE/PB_ROE2 use inline ROE_Q (single-quarter), NOT ROE_TTM — excluded.
_ROE_TTM_FAMILY = {"ROE_TTM", "ROE_TTM_YOY", "ROE_TTM_DELTA", "ROE_TTM_QOQ",
                    "ROE_TTM_DELTA_Q", "ROE_TTM_YOY_DELTA_Q", "ROE_TTM_YOY_QOQ",
                    "ROE_RANK_STB_3Y", "ROE_PROTECTOR"}
_ROE_Q_FAMILY = {"ROE_Q", "PB_ROE"}
_ROA_Q_FAMILY = {"ROA_Q"}
_ROA_TTM_FAMILY = {"ROA_TTM"}
_ROIC_Q_FAMILY = {"ROIC_Q"}
_ROIC_TTM_FAMILY = {"ROIC_TTM"}

# factor matrix → family mapping
_FACTOR_MATRIX_FAMILIES: dict[str, set[str]] = {
    ROE_TTM_MATRIX: _ROE_TTM_FAMILY,
    ROE_Q_MATRIX: _ROE_Q_FAMILY,
    ROA_Q_MATRIX: _ROA_Q_FAMILY,
    ROA_TTM_MATRIX: _ROA_TTM_FAMILY,
    ROIC_Q_MATRIX: _ROIC_Q_FAMILY,
    ROIC_TTM_MATRIX: _ROIC_TTM_FAMILY,
}
_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_NP_PARENT = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_NONREC_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
_M_TOTAL_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
_M_OPPROFIT = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_INCOME_TAX = "ricequant_cn_eq_stock_fin_is_all_income_tax"
_M_FIN_EXPENSE = "ricequant_cn_eq_stock_fin_is_all_financing_expense"
_M_SHORT_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_short_term_loans"
_M_FIN_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_financial_liabilities"
_M_NON_CURRENT_DUE_1Y = "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year"
_M_SHORT_TERM_DEBT = "ricequant_cn_eq_stock_fin_bs_all_short_term_debt"
_M_LONG_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_long_term_loans"
_M_BOND_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_bond_payable"
_M_LONG_TERM_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_long_term_payable"
_M_LIABILITIES_FOR_SALE = "ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale"
RAW_EARNINGS_ADJUST = PROJECT_ROOT / ".data/raw/gogoal/earnings_adjust"
RAW_REPORT = PROJECT_ROOT / ".data/raw/gogoal/report"
RAW_FUND_BASICINFO = PROJECT_ROOT / ".data/raw/gild/cn_fund_basicinfo/all.parquet"
LISTED_DATE_MATRIX = "ricequant_cn_cs_basicinfo_listed_date"
ANNUAL_ANN_MATRIX = "gild_cn_eq_stock_fininfo_is_q_infopubldate_days"
FUND_PORTFOLIO_LONG_MATRIX = "gild_cn_fund_portfolio_ootv_long"
CLOSE_ADJ_MATRIX = "ricequant_cn_eq_stock_quote_1d_close_adj"
TRADING_CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"
RQ_SW1_MATRIX = "ricequant_cn_eq_stock_industry_sw1_firstindustrycode"
RQ_NP_PARENT_YTD_MATRIX = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
MATRIX_ROOT = PROJECT_ROOT / ".data" / "matrix"
TEMP_ROOT = PROJECT_ROOT / ".data" / "temp_matrix"

STOCK_FUND_TYPE = 1101
HYBRID_FUND_TYPE = 1103
NON_INDEX_INVESTMENT_TYPE = 16
REGULAR_FUND_NATURE = 1
FOF_YES = 1
PENSION_TARGET_YES = 1
PORTFOLIO_INVEST_TYPES = {1, 2}
KEY_STOCK_TOP_N = 10


def _parse_factor_codes(value: str) -> set[str]:
    return {item.strip() for item in value.split(",") if item.strip()}


def _needed_matrices(factors: set[str]) -> set[str]:
    needed: set[str] = set()
    if factors:
        needed.add(STATIC_SW1_MATRIX)
    for factor in factors:
        needed.update(TEMP_FACTOR_MAP.get(factor, ()))
    for matrix_name, family in _FACTOR_MATRIX_FAMILIES.items():
        if factors & family:
            needed.add(matrix_name)
    return needed


def _date_arg(value: str | None) -> pd.Timestamp:
    if value:
        return pd.Timestamp(value).normalize()
    return pd.Timestamp.today().normalize()


def _upstream_paths() -> list[Path]:
    paths = [
        *sorted(RAW_EARNINGS_ADJUST.glob("*.parquet")),
        *sorted(RAW_REPORT.glob("*.parquet")),
        MATRIX_ROOT / f"{LISTED_DATE_MATRIX}.parquet",
        MATRIX_ROOT / f"{ANNUAL_ANN_MATRIX}.parquet",
    ]
    return [path for path in paths if path.exists()]


def _fund_upstream_paths() -> list[Path]:
    paths = [
        MATRIX_ROOT / f"{FUND_PORTFOLIO_LONG_MATRIX}.parquet",
        MATRIX_ROOT / f"{CLOSE_ADJ_MATRIX}.parquet",
        RAW_FUND_BASICINFO,
    ]
    return [path for path in paths if path.exists()]


def _ueperc_upstream_paths() -> list[Path]:
    paths = [
        *sorted(RAW_REPORT.glob("*.parquet")),
        MATRIX_ROOT / f"{RQ_NP_PARENT_YTD_MATRIX}.parquet",
        MATRIX_ROOT / f"{TRADING_CALENDAR_MATRIX}.parquet",
        MATRIX_ROOT / f"{LISTED_DATE_MATRIX}.parquet",
        MATRIX_ROOT / f"{ANNUAL_ANN_MATRIX}.parquet",
        MATRIX_ROOT / f"{CLOSE_ADJ_MATRIX}.parquet",
    ]
    return [path for path in paths if path.exists()]


def _static_sw1_upstream_paths() -> list[Path]:
    return [
        path
        for path in [
            MATRIX_ROOT / f"{RQ_SW1_MATRIX}.parquet",
            MATRIX_ROOT / f"{TRADING_CALENDAR_MATRIX}.parquet",
        ]
        if path.exists()
    ]


def _matrix_max_date(path: Path) -> pd.Timestamp | None:
    if not path.exists():
        return None
    df = pd.read_parquet(path)
    if df.empty:
        return None
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "ann_date" if "ann_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    dates = pd.to_datetime(values)
    if len(dates) == 0:
        return None
    return pd.Timestamp(dates.max()).normalize()


def _is_fresh(matrix_name: str, *, target_end: pd.Timestamp, upstream_paths: Iterable[Path]) -> bool:
    from quant_core.data.adapter.matrix_governance import is_temp_matrix_name
    root = TEMP_ROOT if is_temp_matrix_name(matrix_name) else MATRIX_ROOT
    path = root / f"{matrix_name}.parquet"
    if not path.exists():
        return False
    max_date = _matrix_max_date(path)
    if max_date is None or max_date < target_end:
        return False
    matrix_mtime = path.stat().st_mtime
    return all(up.stat().st_mtime <= matrix_mtime for up in upstream_paths if up.exists())


def _read_partitions(root: Path, columns: list[str]) -> pd.DataFrame:
    frames = []
    for path in sorted(root.glob("*.parquet")):
        frame = pd.read_parquet(path, columns=columns)
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def _ensure_fund_portfolio_long_matrix() -> None:
    path = MATRIX_ROOT / f"{FUND_PORTFOLIO_LONG_MATRIX}.parquet"
    if path.exists():
        return
    from data.pipeline.sources.gild.cn_fund_portfolio.build_portfolio_long_matrix import (
        _load_raw as _load_fund_portfolio_raw,
        write_matrix as _write_fund_portfolio_matrix,
    )

    raw = _load_fund_portfolio_raw()
    _write_fund_portfolio_matrix(raw)


def _wind_symbol(value: object) -> str:
    return normalize_symbol(str(value).strip(), "stock")


def _secucode(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text.zfill(6)


def _is_active_equity_style(frame: pd.DataFrame) -> pd.Series:
    style = frame["invest_style_name"].fillna("")
    stock_type = frame["fundtypecode"] == STOCK_FUND_TYPE
    flexible = (frame["fundtypecode"] == HYBRID_FUND_TYPE) & style.str.contains("灵活配置型", regex=False)
    partial_stock_hybrid = (frame["fundtypecode"] == HYBRID_FUND_TYPE) & (
        style.str.contains("积极配置", regex=False)
        | style.str.contains("行业混合", regex=False)
    )
    return stock_type | flexible | partial_stock_hybrid


def _load_active_equity_fund_info() -> pd.DataFrame:
    if not RAW_FUND_BASICINFO.exists():
        raise FileNotFoundError(f"missing raw file: {RAW_FUND_BASICINFO}")
    cols = [
        "secucode",
        "maincode",
        "fundtypecode",
        "investmenttype",
        "invest_style_name",
        "fundnature",
        "iffof",
        "ifpensiontarget",
        "establishmentdate",
        "enclearingdate",
        "lastoperationdate",
    ]
    basic = pd.read_parquet(RAW_FUND_BASICINFO, columns=cols)
    basic["secucode"] = basic["secucode"].map(_secucode)
    basic["maincode"] = basic["maincode"].map(_secucode)
    for col in ["establishmentdate", "enclearingdate", "lastoperationdate"]:
        basic[col] = pd.to_datetime(basic[col], errors="coerce").dt.normalize()
    return basic.loc[
        (basic["investmenttype"] == NON_INDEX_INVESTMENT_TYPE)
        & (basic["fundnature"] == REGULAR_FUND_NATURE)
        & (basic["iffof"] != FOF_YES)
        & (basic["ifpensiontarget"] != PENSION_TARGET_YES)
        & _is_active_equity_style(basic)
    ].copy()


def _load_fund_portfolio_long() -> pd.DataFrame:
    _ensure_fund_portfolio_long_matrix()
    frame = MatrixAdapter(code_style="wind").load_frame(FUND_PORTFOLIO_LONG_MATRIX, warn_stale=False)
    if frame.empty:
        return pd.DataFrame()
    out = frame.reset_index()
    out = out.rename(columns={"ann_date": "infopubldate", "biz_date": "reportdate"})
    out["fundcode"] = out["fundcode"].map(_secucode)
    out["stockcode"] = out["stockcode"].map(_secucode)
    out["reportdate"] = pd.to_datetime(out["reportdate"], errors="coerce").dt.normalize()
    out["infopubldate"] = pd.to_datetime(out["infopubldate"], errors="coerce").dt.normalize()
    out["serialnumber"] = pd.to_numeric(out["serialnumber"], errors="coerce")
    out["investtype"] = pd.to_numeric(out["investtype"], errors="coerce")
    out["sharesholding"] = pd.to_numeric(out["sharesholding"], errors="coerce")
    out = out.dropna(subset=["fundcode", "stockcode", "reportdate", "infopubldate", "sharesholding"])
    return out


def _filtered_legacy_key_holdings() -> pd.DataFrame:
    holdings = _load_fund_portfolio_long()
    if holdings.empty:
        return pd.DataFrame(columns=["reportdate", "stockcode", "num"])
    fund_info = _load_active_equity_fund_info()
    active_funds = set(fund_info["secucode"])
    fund_to_main = fund_info.set_index("secucode")["maincode"].to_dict()
    canonical_info = (
        fund_info.assign(is_main=lambda x: x["secucode"] == x["maincode"])
        .sort_values(["maincode", "is_main", "secucode"], ascending=[True, False, True])
        .drop_duplicates("maincode", keep="first")
        .set_index("maincode")
    )

    df = holdings.loc[
        holdings["fundcode"].isin(active_funds)
        & (holdings["serialnumber"] <= KEY_STOCK_TOP_N)
        & holdings["investtype"].isin(PORTFOLIO_INVEST_TYPES)
    ].copy()
    df = df[df["stockcode"].str.fullmatch(r"\d{6}")]
    if df.empty:
        return pd.DataFrame(columns=["reportdate", "stockcode", "num"])
    df["main_fundcode"] = df["fundcode"].map(fund_to_main).fillna(df["fundcode"])

    period_reps = (
        df.assign(is_main_code=lambda x: x["fundcode"] == x["main_fundcode"])
        .groupby(["main_fundcode", "reportdate", "infopubldate", "fundcode"], as_index=False)
        .agg(n_rows=("stockcode", "nunique"), is_main_code=("is_main_code", "max"))
        .sort_values(
            ["main_fundcode", "reportdate", "infopubldate", "is_main_code", "n_rows", "fundcode"],
            ascending=[True, True, True, False, False, True],
        )
        .drop_duplicates(["main_fundcode", "reportdate", "infopubldate"], keep="first")
        .rename(columns={"fundcode": "representative_fundcode"})
    )
    df = df.merge(
        period_reps[["main_fundcode", "reportdate", "infopubldate", "representative_fundcode"]],
        on=["main_fundcode", "reportdate", "infopubldate"],
        how="inner",
    )
    df = df[df["fundcode"] == df["representative_fundcode"]].copy()
    df["fundcode"] = df["main_fundcode"]

    lifecycle = canonical_info[
        ["establishmentdate", "enclearingdate", "lastoperationdate"]
    ].reset_index()
    df = df.merge(lifecycle, left_on="fundcode", right_on="maincode", how="left")
    established = df["establishmentdate"].isna() | (df["reportdate"] > df["establishmentdate"])
    not_after_clearing = df["enclearingdate"].isna() | (df["reportdate"] < df["enclearingdate"])
    not_after_last_operation = df["lastoperationdate"].isna() | (df["reportdate"] <= df["lastoperationdate"])
    df = df[established & not_after_clearing & not_after_last_operation].copy()

    report_md = df["reportdate"].dt.strftime("%m%d")
    df = df[report_md.isin({"0331", "0630", "0930", "1231"})]
    if df.empty:
        return pd.DataFrame(columns=["reportdate", "stockcode", "num"])
    return (
        df.groupby(["reportdate", "stockcode"], as_index=False)["sharesholding"]
        .sum()
        .rename(columns={"sharesholding": "num"})
        .sort_values(["reportdate", "stockcode"])
    )


def _add_last_quarter_num(df: pd.DataFrame) -> pd.DataFrame:
    prev = df[["reportdate", "stockcode", "num"]].copy().rename(columns={"num": "last_num"})
    prev["reportdate"] = pd.to_datetime(prev["reportdate"]) + QuarterEnd(1)
    out = df.merge(prev, on=["reportdate", "stockcode"], how="left")
    out["last_num"] = out["last_num"].fillna(0.0)
    return out


def _quarter_average_close(reportdates: pd.DatetimeIndex, stocks: list[str]) -> pd.DataFrame:
    close = MatrixAdapter(code_style="wind").get_matrix(CLOSE_ADJ_MATRIX, warn_stale=False)
    if close.empty:
        return pd.DataFrame(columns=["reportdate", "stockcode", "n_close"])
    close = close.copy()
    close.index = pd.to_datetime(close.index)
    close = close.reindex(columns=stocks)
    qavg = close.resample("QE").mean()
    qavg = qavg.loc[qavg.index.intersection(reportdates)]
    if qavg.empty:
        return pd.DataFrame(columns=["reportdate", "stockcode", "n_close"])
    long = qavg.stack(future_stack=True).rename("n_close").reset_index()
    long.columns = ["reportdate", "stockcode", "n_close"]
    return long


def _legacy_fund_mktcap_chg_panel() -> pd.DataFrame:
    holdings = _filtered_legacy_key_holdings()
    if holdings.empty:
        return pd.DataFrame()
    holdings = _add_last_quarter_num(holdings)
    holdings["stockcode"] = holdings["stockcode"].map(_wind_symbol)
    reportdates = pd.DatetimeIndex(holdings["reportdate"].drop_duplicates().sort_values())
    stocks = sorted(holdings["stockcode"].drop_duplicates())
    avg_price = _quarter_average_close(reportdates, stocks)
    merged = holdings.merge(avg_price, on=["reportdate", "stockcode"], how="inner")
    merged = merged.dropna(subset=["n_close"])
    if merged.empty:
        return pd.DataFrame()
    merged["fund_mktcap_chg"] = (merged["num"] - merged["last_num"]) * merged["n_close"]
    merged["ann_date"] = pd.to_datetime(merged["reportdate"]) + MonthEnd(1)
    merged["biz_date"] = pd.to_datetime(merged["reportdate"])
    wide = (
        merged.pivot_table(
            index=["ann_date", "biz_date"],
            columns="stockcode",
            values="fund_mktcap_chg",
            aggfunc="sum",
        )
        .sort_index()
    )
    close_cols = MatrixAdapter(code_style="wind").get_matrix(CLOSE_ADJ_MATRIX, warn_stale=False).columns
    wide = wide.reindex(columns=close_cols).fillna(0.0).astype("float32")
    return wide


def _load_listed_dates() -> pd.Series:
    listed = MatrixAdapter(code_style="wind").get_matrix(LISTED_DATE_MATRIX, warn_stale=False)
    if listed.empty:
        return pd.Series(dtype="datetime64[ns]")
    row = listed.iloc[0]
    row.index = pd.Index([_wind_symbol(col) for col in row.index])
    return pd.to_datetime(row, errors="coerce")


def _load_annual_ann_dates() -> pd.DataFrame:
    ann = MatrixAdapter(code_style="wind").get_matrix(ANNUAL_ANN_MATRIX, warn_stale=False)
    if ann.empty:
        return pd.DataFrame(columns=["trade_code", "report_year", "ann_dt"])
    biz = pd.to_datetime(ann.index)
    annual = ann.loc[biz.strftime("%m%d") == "1231"]
    if annual.empty:
        return pd.DataFrame(columns=["trade_code", "report_year", "ann_dt"])
    annual = annual.copy()
    annual.columns = pd.Index([_wind_symbol(col) for col in annual.columns], name="trade_code")
    stacked = annual.stack(future_stack=True).dropna().rename("ann_days")
    frame = stacked.reset_index()
    frame["trade_code"] = frame["trade_code"].map(_wind_symbol)
    frame["report_year"] = pd.to_datetime(frame["biz_date"]).dt.year.astype(str)
    frame["ann_dt"] = pd.Timestamp("1970-01-01") + pd.to_timedelta(
        pd.to_numeric(frame["ann_days"], errors="coerce"),
        unit="D",
    )
    frame = frame.dropna(subset=["ann_dt"])
    # Use first annual disclosure as the FY rollover boundary.
    return (
        frame.groupby(["trade_code", "report_year"], as_index=False)["ann_dt"]
        .min()
    )


def _apply_legacy_get_fy(df: pd.DataFrame, ann_dates: pd.DataFrame, listed_dates: pd.Series) -> pd.DataFrame:
    df = df.copy()
    df["trade_code"] = df["trade_code"].map(_wind_symbol)
    df = df[~df["trade_code"].str.endswith(".BJ", na=False)]
    df = df[~df["trade_code"].str.startswith("A", na=False)]
    df["dt"] = pd.to_datetime(df["dt"])
    df["report_year"] = pd.to_numeric(df["report_year"], errors="coerce").astype("Int64").astype(str)
    df["pre_report_year"] = (df["report_year"].astype(int) - 1).astype(str)
    df["pre2_report_year"] = (df["report_year"].astype(int) - 2).astype(str)

    listed = listed_dates.rename("ipo_dt").reset_index().rename(columns={"index": "trade_code"})
    df = df.merge(listed, on="trade_code", how="left")
    df = df[(df["ipo_dt"].isna()) | (df["dt"] > df["ipo_dt"])]

    cur = ann_dates.rename(columns={"ann_dt": "ann_dt"})
    prev = ann_dates.rename(columns={"report_year": "pre_report_year", "ann_dt": "pre_ann_dt"})
    prev2 = ann_dates.rename(columns={"report_year": "pre2_report_year", "ann_dt": "pre2_ann_dt"})
    df = df.merge(cur, on=["trade_code", "report_year"], how="left")
    df = df.merge(prev, on=["trade_code", "pre_report_year"], how="left")
    df = df.merge(prev2, on=["trade_code", "pre2_report_year"], how="left")
    df = df.dropna(subset=["ann_dt", "pre_ann_dt", "pre2_ann_dt"], how="all")

    ann = df["ann_dt"]
    pre = df["pre_ann_dt"]
    pre2 = df["pre2_ann_dt"]
    dt = df["dt"]
    fyn = pd.Series(pd.NA, index=df.index, dtype="object")

    mask = ann.notna() & pre.notna() & pre2.notna()
    fyn.loc[mask & (dt >= pre) & (dt < ann)] = "FY1"
    fyn.loc[mask & (dt >= pre2) & (dt < pre)] = "FY2"

    mask = ann.isna() & pre.notna() & pre2.notna()
    fyn.loc[mask & (dt >= pre)] = "FY1"
    fyn.loc[mask & (dt >= pre2) & (dt < pre)] = "FY2"

    mask = ann.isna() & pre.isna() & pre2.notna()
    fyn.loc[mask & (dt >= pre2)] = "FY2"

    mask = ann.notna() & pre.notna() & pre2.isna()
    fyn.loc[mask & (dt >= pre) & (dt < ann)] = "FY1"
    fyn.loc[mask & (dt < pre)] = "FY2"

    # Legacy bug compatibility: the branch with current ann only was omitted.

    mask = ann.isna() & pre.notna() & pre2.isna()
    fyn.loc[mask & (dt >= pre)] = "FY1"
    fyn.loc[mask & (dt < pre)] = "FY2"

    out = df.copy()
    out["fyn"] = fyn
    return out


def _legacy_np_adjust_panel() -> pd.DataFrame:
    adjust = _read_partitions(
        RAW_EARNINGS_ADJUST,
        ["report_id", "stock_code", "report_year", "np_adjust_rate"],
    )
    adjust = adjust.dropna(subset=["np_adjust_rate", "report_id", "stock_code", "report_year"])
    if adjust.empty:
        return pd.DataFrame(columns=["date", "symbol", "np_adjust"])
    report = _read_partitions(
        RAW_REPORT,
        ["report_id", "create_date", "report_year", "report_quarter"],
    )
    report = report.dropna(subset=["report_id", "create_date", "report_year", "report_quarter"])
    report = report[pd.to_numeric(report["report_quarter"], errors="coerce") == 4]
    report["report_year"] = pd.to_numeric(report["report_year"], errors="coerce").astype("Int64")
    adjust["report_year"] = pd.to_numeric(adjust["report_year"], errors="coerce").astype("Int64")
    report = report.dropna(subset=["report_year"])
    adjust = adjust.dropna(subset=["report_year"])
    report = report.drop_duplicates(["report_id", "report_year"], keep="last")

    merged = adjust.merge(
        report[["report_id", "report_year", "create_date"]],
        on=["report_id", "report_year"],
        how="inner",
    )
    if merged.empty:
        return pd.DataFrame(columns=["date", "symbol", "np_adjust"])
    merged = merged.rename(columns={"create_date": "dt", "stock_code": "trade_code"})
    merged["np_adjust_rate"] = pd.to_numeric(merged["np_adjust_rate"], errors="coerce")
    merged = merged.dropna(subset=["np_adjust_rate"])

    ann_dates = _load_annual_ann_dates()
    listed_dates = _load_listed_dates()
    merged = _apply_legacy_get_fy(merged, ann_dates, listed_dates)
    merged = merged[merged["fyn"] == "FY1"]
    merged = merged.dropna(subset=["dt", "trade_code", "np_adjust_rate"])
    if merged.empty:
        return pd.DataFrame(columns=["date", "symbol", "np_adjust"])

    merged = merged.sort_values("dt")
    dt_values = merged["dt"].to_numpy(dtype="datetime64[ns]")
    unique_dates = pd.DatetimeIndex(merged["dt"].drop_duplicates().sort_values())
    rows: list[pd.Series] = []
    for current in unique_dates:
        left = current - pd.DateOffset(months=1)
        start_pos = dt_values.searchsorted(np.datetime64(left), side="left")
        end_pos = dt_values.searchsorted(np.datetime64(current), side="right")
        window = merged.iloc[start_pos:end_pos]
        if window.empty:
            continue
        series = window.groupby("trade_code")["np_adjust_rate"].median()
        if series.empty:
            continue
        series.name = current
        rows.append(series)
    if not rows:
        return pd.DataFrame(columns=["date", "symbol", "np_adjust"])

    wide = pd.DataFrame(rows).sort_index()
    calendar = pd.date_range(wide.index[0], pd.Timestamp.today().normalize(), freq="D")
    wide = wide.reindex(calendar).ffill(limit=20)
    long = wide.stack(future_stack=True).dropna().rename("np_adjust").reset_index()
    long.columns = ["date", "symbol", "np_adjust"]
    long["date"] = pd.to_datetime(long["date"])
    long["symbol"] = long["symbol"].map(_wind_symbol)
    return long


def _open_trading_dates() -> pd.DatetimeIndex:
    calendar = MatrixAdapter(code_style="wind").get_matrix(TRADING_CALENDAR_MATRIX, warn_stale=False)
    if calendar.empty:
        raise RuntimeError(f"{TRADING_CALENDAR_MATRIX} is empty")
    calendar.index = pd.DatetimeIndex(pd.to_datetime(calendar.index)).normalize()
    open_mask = calendar.astype(float).fillna(0.0).max(axis=1).gt(0)
    dates = pd.DatetimeIndex(calendar.index[open_mask]).sort_values().unique()
    if dates.empty:
        raise RuntimeError("trading calendar has no open dates")
    return dates


def _map_to_next_trading_day(values: pd.Series, trading_dates: pd.DatetimeIndex) -> pd.Series:
    dates = pd.DatetimeIndex(pd.to_datetime(values, errors="coerce")).normalize()
    out = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    valid = ~dates.isna()
    if not bool(valid.any()):
        return out
    valid_dates = dates[valid]
    pos = trading_dates.searchsorted(valid_dates, side="left")
    in_range = pos < len(trading_dates)
    mapped = pd.Series(pd.NaT, index=valid_dates, dtype="datetime64[ns]")
    mapped.iloc[np.flatnonzero(in_range)] = trading_dates.take(pos[in_range]).to_numpy()
    out.loc[valid] = mapped.to_numpy()
    return out


def _report_period_minus_quarters(values: pd.Series, n: int) -> pd.Series:
    dates = pd.to_datetime(values.astype(str), format="%Y%m%d", errors="coerce")
    shifted = (dates.dt.to_period("Q") - int(n)).dt.to_timestamp(how="end").dt.normalize()
    return shifted.dt.strftime("%Y%m%d")


def _merge_report_period_lag(
    frame: pd.DataFrame,
    value_col: str,
    n: int,
    new_col: str,
) -> pd.DataFrame:
    out = frame.copy()
    key = f"__lag_{n}q_report_period"
    out[key] = _report_period_minus_quarters(out["report_period"], n)
    lag = (
        frame[["trade_code", "report_period", value_col]]
        .drop_duplicates(["trade_code", "report_period"], keep="last")
        .rename(columns={"report_period": key, value_col: new_col})
    )
    out = out.merge(lag, on=["trade_code", key], how="left")
    return out.drop(columns=[key])


def _load_legacy_real_np_parent(trading_dates: pd.DatetimeIndex, *, end: pd.Timestamp) -> pd.DataFrame:
    fin = MatrixAdapter(code_style="wind").load_frame(RQ_NP_PARENT_YTD_MATRIX, warn_stale=False)
    if fin.empty or not isinstance(fin.index, pd.MultiIndex):
        return pd.DataFrame(
            columns=["trade_code", "report_period", "dt", "last_dt", "i_NI3_Q", "i_NI3_YTD", "report_year"]
        )
    stacked = fin.stack(future_stack=True).dropna().rename("i_NI3_YTD").reset_index()
    stacked.columns = ["ann_date", "biz_date", "trade_code", "i_NI3_YTD"]
    stacked["ann_date"] = pd.to_datetime(stacked["ann_date"], errors="coerce").dt.normalize()
    stacked["biz_date"] = pd.to_datetime(stacked["biz_date"], errors="coerce").dt.normalize()
    stacked["trade_code"] = stacked["trade_code"].map(_wind_symbol)
    stacked["i_NI3_YTD"] = pd.to_numeric(stacked["i_NI3_YTD"], errors="coerce")
    stacked = stacked.dropna(subset=["ann_date", "biz_date", "trade_code", "i_NI3_YTD"])
    stacked = stacked[stacked["biz_date"].dt.strftime("%m%d").isin({"0331", "0630", "0930", "1231"})]
    if stacked.empty:
        return pd.DataFrame(
            columns=["trade_code", "report_period", "dt", "last_dt", "i_NI3_Q", "i_NI3_YTD", "report_year"]
        )

    # Legacy financial tables used one value per report period.  Earlier smoke
    # tests showed the first visible non-null version matches old samples best.
    stacked = (
        stacked.sort_values(["trade_code", "biz_date", "ann_date"])
        .drop_duplicates(["trade_code", "biz_date"], keep="first")
        .reset_index(drop=True)
    )
    stacked["dt"] = _map_to_next_trading_day(stacked["ann_date"], trading_dates)
    stacked = stacked.dropna(subset=["dt"])
    stacked = stacked[stacked["dt"] <= end]
    if stacked.empty:
        return pd.DataFrame(
            columns=["trade_code", "report_period", "dt", "last_dt", "i_NI3_Q", "i_NI3_YTD", "report_year"]
        )

    stacked["report_period"] = stacked["biz_date"].dt.strftime("%Y%m%d")
    prev_key = _report_period_minus_quarters(stacked["report_period"], 1)
    prev = (
        stacked[["trade_code", "report_period", "i_NI3_YTD", "dt"]]
        .rename(
            columns={
                "report_period": "__prev_report_period",
                "i_NI3_YTD": "__prev_ytd",
                "dt": "last_dt",
            }
        )
        .drop_duplicates(["trade_code", "__prev_report_period"], keep="last")
    )
    stacked["__prev_report_period"] = prev_key
    stacked = stacked.merge(prev, on=["trade_code", "__prev_report_period"], how="left")
    same_year = stacked["biz_date"].dt.year.eq(pd.to_datetime(stacked["__prev_report_period"], errors="coerce").dt.year)
    stacked["i_NI3_Q"] = stacked["i_NI3_YTD"] - stacked["__prev_ytd"]
    stacked.loc[~same_year, "i_NI3_Q"] = stacked.loc[~same_year, "i_NI3_YTD"]
    stacked["report_year"] = stacked["biz_date"].dt.year.astype(str)
    return stacked[
        ["trade_code", "report_period", "dt", "last_dt", "i_NI3_Q", "i_NI3_YTD", "report_year"]
    ].dropna(subset=["dt", "last_dt", "i_NI3_Q", "i_NI3_YTD"])


def _legacy_ueperc_panel(*, end: pd.Timestamp) -> pd.DataFrame:
    trading_dates = _open_trading_dates()
    forecast = _read_partitions(
        RAW_REPORT,
        [
            "stock_code",
            "create_date",
            "report_year",
            "report_quarter",
            "reliability",
            "organ_id",
            "forecast_np",
        ],
    )
    forecast = forecast.dropna(
        subset=["stock_code", "create_date", "report_year", "report_quarter", "reliability", "organ_id", "forecast_np"]
    )
    forecast["dt"] = pd.to_datetime(forecast["create_date"], errors="coerce").dt.normalize()
    forecast["report_year"] = pd.to_numeric(forecast["report_year"], errors="coerce").astype("Int64")
    forecast["report_quarter"] = pd.to_numeric(forecast["report_quarter"], errors="coerce")
    forecast["forecast_np"] = pd.to_numeric(forecast["forecast_np"], errors="coerce") * 10000.0
    forecast = forecast.loc[
        (forecast["dt"] >= pd.Timestamp("2005-01-01"))
        & (forecast["dt"] <= end)
        & forecast["report_year"].notna()
        & forecast["forecast_np"].notna()
        & forecast["report_quarter"].eq(4)
    ].copy()
    if forecast.empty:
        return pd.DataFrame()

    forecast["trade_code"] = forecast["stock_code"].map(_wind_symbol)
    forecast["report_year"] = forecast["report_year"].astype(int).astype(str)
    forecast = forecast[["dt", "trade_code", "organ_id", "forecast_np", "report_year"]]
    forecast = _apply_legacy_get_fy(forecast, _load_annual_ann_dates(), _load_listed_dates())
    forecast = forecast[forecast["fyn"] == "FY1"].rename(columns={"dt": "con_dt"})
    forecast = forecast.dropna(subset=["con_dt", "trade_code", "organ_id", "forecast_np", "report_year"])
    if forecast.empty:
        return pd.DataFrame()

    real = _load_legacy_real_np_parent(trading_dates, end=end)
    if real.empty:
        return pd.DataFrame()
    merged = forecast.merge(real, on=["trade_code", "report_year"], how="inner")
    merged = merged[(merged["con_dt"] >= merged["last_dt"]) & (merged["con_dt"] < merged["dt"])]
    if merged.empty:
        return pd.DataFrame()

    merged = (
        merged.sort_values(["trade_code", "report_period", "organ_id", "con_dt"])
        .drop_duplicates(["trade_code", "report_period", "organ_id"], keep="last")
    )
    grouped = (
        merged.groupby(
            ["trade_code", "report_period", "dt", "last_dt", "i_NI3_Q", "i_NI3_YTD"],
            as_index=False,
        )["forecast_np"]
        .mean()
        .sort_values(["trade_code", "report_period"])
    )
    if grouped.empty:
        return pd.DataFrame()

    grouped["forecast_remain"] = grouped["forecast_np"] - grouped["i_NI3_YTD"]
    grouped = _merge_report_period_lag(grouped, "i_NI3_YTD", 4, "i_NI3_YTD_LY")
    grouped["year"] = (grouped["report_period"].str[:4].astype(int) - 1).astype(str) + "1231"
    annual = grouped[["report_period", "trade_code", "i_NI3_YTD"]].rename(
        columns={"report_period": "year", "i_NI3_YTD": "i_NI3_YTD_LY_END"}
    )
    grouped = grouped.merge(annual, on=["year", "trade_code"], how="left")
    grouped["real_remain_ly"] = grouped["i_NI3_YTD_LY_END"] - grouped["i_NI3_YTD_LY"]

    non_annual = grouped["report_period"].str[4:] != "1231"
    grouped.loc[non_annual, "forecast_yoy"] = (
        grouped.loc[non_annual, "forecast_remain"] - grouped.loc[non_annual, "real_remain_ly"]
    ) / grouped.loc[non_annual, "real_remain_ly"].abs()
    grouped.loc[~non_annual, "forecast_yoy"] = (
        grouped.loc[~non_annual, "forecast_np"] - grouped.loc[~non_annual, "i_NI3_YTD_LY_END"]
    ) / grouped.loc[~non_annual, "i_NI3_YTD_LY_END"].abs()

    grouped = _merge_report_period_lag(grouped, "i_NI3_Q", 4, "i_NI3_Q_LY")
    grouped["forecast_np_q"] = grouped["i_NI3_Q_LY"].abs() * grouped["forecast_yoy"] + grouped["i_NI3_Q_LY"]
    grouped["ueperc"] = (grouped["i_NI3_Q"] - grouped["forecast_np_q"]) / grouped["forecast_np_q"].abs()
    grouped = grouped.replace([np.inf, -np.inf], np.nan).dropna(subset=["dt", "ueperc"])
    if grouped.empty:
        return pd.DataFrame()

    grouped = (
        grouped.sort_values(["trade_code", "dt", "report_period"])
        .drop_duplicates(["trade_code", "dt"], keep="last")
    )
    wide = grouped.pivot(index="dt", columns="trade_code", values="ueperc").sort_index()
    dates = trading_dates[(trading_dates >= wide.index.min()) & (trading_dates <= end)]
    if dates.empty:
        return pd.DataFrame()
    wide = wide.reindex(dates).ffill(limit=200)
    columns = MatrixAdapter(code_style="wind").list_columns(CLOSE_ADJ_MATRIX, warn_stale=False)["data_columns"]
    wide = wide.reindex(columns=pd.Index(columns)).astype("float32")
    wide.index = pd.DatetimeIndex(wide.index, name="date")
    wide.columns.name = None
    return wide


def build_np_adjust(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    upstream = _upstream_paths()
    if not force and _is_fresh(NP_ADJUST_MATRIX, target_end=end, upstream_paths=upstream):
        return {
            "matrix": NP_ADJUST_MATRIX,
            "action": "skip_fresh",
            "end": str(end.date()),
        }

    long = _legacy_np_adjust_panel()
    if long.empty:
        raise RuntimeError("NP_ADJUST temp matrix build produced no rows")
    builder = MatrixBuilder(
        matrix_root=MATRIX_ROOT,
        temp_matrix_root=TEMP_ROOT,
    )
    paths = builder.build_temp_matrix(
        raw_df=long,
        matrix_name=NP_ADJUST_MATRIX,
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "field": "np_adjust",
        },
        md_meta={
            "matrix_source": "GoGoal earnings_adjust/report detail + annual disclosure anchor",
            "transform_desc": (
                "temp matrix for GoGoal net profit adjustment rate: join rpt_earnings_adjust with "
                "rpt_forecast_stk annual reports, classify FY1 by annual disclosure dates, "
                "take 1-month median np_adjust_rate by stock, then daily ffill(limit=20)"
            ),
            "raw_path": ".data/raw/gogoal/earnings_adjust",
            "raw_fields": [
                "earnings_adjust.report_id",
                "earnings_adjust.stock_code",
                "earnings_adjust.report_year",
                "earnings_adjust.np_adjust_rate",
                "report.create_date",
                "report.report_quarter",
                "gild infopubldate annual anchor",
                "ricequant listed_date",
            ],
            "extract_snippet": "build_temp_matrices.py::build_np_adjust",
            "scope": "A 股全市场 GoGoal 盈利预测调整明细",
            "frequency": "1d",
            "known_limitations": [
                "用于基础因子 NP_ADJUST 的旧口径复现；matrix 名按数据语义命名，不绑定研究项目名",
                "复刻旧 get_fy 中 current-ann-only 分支未纳入的行为",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            "exploration/build_temp_matrices.py --factors NP_ADJUST"
        ),
        upstream_matrices=[
            "gild_cn_eq_stock_fininfo_is_q_infopubldate_days",
            "ricequant_cn_cs_basicinfo_listed_date",
        ],
        user="agent",
        version="v1",
    )
    return {
        "matrix": NP_ADJUST_MATRIX,
        "action": "rebuilt",
        "rows": int(len(long)),
        "date_min": str(long["date"].min().date()),
        "date_max": str(long["date"].max().date()),
        "paths": [str(path.relative_to(PROJECT_ROOT)) for path in paths],
    }


def build_ueperc(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    upstream = _ueperc_upstream_paths()
    if not force and _is_fresh(UEPERC_MATRIX, target_end=end, upstream_paths=upstream):
        return {
            "matrix": UEPERC_MATRIX,
            "action": "skip_fresh",
            "end": str(end.date()),
        }

    panel = _legacy_ueperc_panel(end=end)
    if panel.empty:
        raise RuntimeError("UEPERC temp matrix build produced no rows")
    builder = MatrixBuilder(
        matrix_root=MATRIX_ROOT,
        temp_matrix_root=TEMP_ROOT,
    )
    path = builder.build_temp_frame(
        matrix_df=panel,
        matrix_name=UEPERC_MATRIX,
        md_meta={
            "matrix_source": "GoGoal report detail + RQ PIT income statement net_profit_parent_company",
            "transform_desc": (
                "temp matrix for GoGoal net profit surprise: keep GoGoal report organ-level forecast_np detail, "
                "filter annual report forecasts with reliability, classify FY1 by legacy get_fy annual "
                "disclosure boundary, join RQ PIT first-visible parent net profit by report period, "
                "take each organ's last forecast between previous and current report announcement, average "
                "organ forecasts, split annual forecast into quarterly expected net profit, and daily ffill(limit=200)"
            ),
            "raw_path": ".data/raw/gogoal/report",
            "raw_fields": [
                "report.stock_code",
                "report.create_date",
                "report.report_year",
                "report.report_quarter",
                "report.reliability",
                "report.organ_id",
                "report.forecast_np",
                "ricequant net_profit_parent_company ann_date/biz_date",
                "ricequant trading calendar",
                "gild annual disclosure anchor for legacy get_fy",
            ],
            "extract_snippet": "build_temp_matrices.py::build_ueperc",
            "scope": "A 股全市场 GoGoal 年度归母净利润预测超预期 legacy visibility",
            "frequency": "1d",
            "known_limitations": [
                "用于基础因子 UEPERC 的旧口径复现；matrix 名按数据语义命名，不绑定研究项目名",
                "GoGoal forecast 使用 raw 明细，避免 by-year forecast_np matrix 对同日多机构报告的提前聚合",
                "财报真实值使用 RQ PIT first-visible 归母净利润 YTD 重构单季值；旧源为 Wind/MKT 财务指标，仍可能存在供应商差异",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            "exploration/build_temp_matrices.py --factors UEPERC"
        ),
        upstream_matrices=[
            RQ_NP_PARENT_YTD_MATRIX,
            TRADING_CALENDAR_MATRIX,
            LISTED_DATE_MATRIX,
            ANNUAL_ANN_MATRIX,
            CLOSE_ADJ_MATRIX,
        ],
        user="agent",
        version="v1",
    )
    return {
        "matrix": UEPERC_MATRIX,
        "action": "rebuilt",
        "shape": list(panel.shape),
        "date_min": str(panel.index.min().date()),
        "date_max": str(panel.index.max().date()),
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def build_fund_mktcap_chg(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    upstream = _fund_upstream_paths()
    if not force and _is_fresh(FUND_MKTCAP_CHG_MATRIX, target_end=end, upstream_paths=upstream):
        return {
            "matrix": FUND_MKTCAP_CHG_MATRIX,
            "action": "skip_fresh",
            "end": str(end.date()),
        }

    panel = _legacy_fund_mktcap_chg_panel()
    if panel.empty:
        raise RuntimeError("FUND_MKTCAP_CHG temp matrix build produced no rows")
    builder = MatrixBuilder(
        matrix_root=MATRIX_ROOT,
        temp_matrix_root=TEMP_ROOT,
    )
    path = builder.build_temp_frame(
        matrix_df=panel,
        matrix_name=FUND_MKTCAP_CHG_MATRIX,
        md_meta={
            "matrix_source": "Gild fund_portfolio OOTV-long + Gild fund_basicinfo + RQ adjusted close",
            "transform_desc": (
                "temp matrix for Gild top10 fund holding market-cap change: filter active-equity main funds, "
                "keep serialnumber<=10 and investtype in (1,2), aggregate shares by stock/reportdate, "
                "merge previous-quarter shares by old last_n_q quarter mapping, multiply by quarterly "
                "average adjusted close, then expose ann_date=reportdate+MonthEnd(1), biz_date=reportdate"
            ),
            "raw_path": ".data/raw/gild/cn_fund_portfolio",
            "raw_fields": [
                "fund_portfolio.fundcode",
                "fund_portfolio.reportdate",
                "fund_portfolio.infopubldate",
                "fund_portfolio.serialnumber",
                "fund_portfolio.investtype",
                "fund_portfolio.stockcode",
                "fund_portfolio.sharesholding",
                "fund_basicinfo.secucode/maincode/fundtypecode/investmenttype/invest_style_name",
                "ricequant close_adj quarterly mean",
            ],
            "extract_snippet": "build_temp_matrices.py::build_fund_mktcap_chg",
            "scope": "A 股全市场公募主动权益基金季度前十大重仓变化金额 legacy visibility",
            "frequency": "quarterly_event",
            "known_limitations": [
                "用于基础因子 FUND_MKTCAP_CHG 的旧口径复现；matrix 名按数据语义命名，不绑定研究项目名",
                "旧脚本使用 report_period+MonthEnd(1) 作为可见日；本 temp matrix 保留 ann_date=legacy visibility, biz_date=reportdate",
                "主动权益三类使用 Gild 当前基金档案近似：股票型、灵活配置型、偏股混合型",
                "基础持仓长表不筛基金类型；筛选和聚合均由本 owner temp pipeline 维护",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            "exploration/build_temp_matrices.py --factors FUND_MKTCAP_CHG"
        ),
        upstream_matrices=[
            FUND_PORTFOLIO_LONG_MATRIX,
            CLOSE_ADJ_MATRIX,
        ],
        user="agent",
        version="v1",
    )
    return {
        "matrix": FUND_MKTCAP_CHG_MATRIX,
        "action": "rebuilt",
        "shape": list(panel.shape),
        "ann_min": str(panel.index.get_level_values("ann_date").min().date()),
        "ann_max": str(panel.index.get_level_values("ann_date").max().date()),
        "biz_min": str(panel.index.get_level_values("biz_date").min().date()),
        "biz_max": str(panel.index.get_level_values("biz_date").max().date()),
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def build_static_sw1(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    upstream = _static_sw1_upstream_paths()
    if not force and _is_fresh(STATIC_SW1_MATRIX, target_end=end, upstream_paths=upstream):
        return {
            "matrix": STATIC_SW1_MATRIX,
            "action": "skip_fresh",
            "end": str(end.date()),
        }

    adapter = MatrixAdapter(
        matrix_root=MATRIX_ROOT,
        temp_matrix_root=TEMP_ROOT,
        code_style="ricequant",
        auto_update=False,
    )
    industry = adapter.get_matrix(RQ_SW1_MATRIX, warn_stale=False)
    if industry.empty:
        raise RuntimeError(f"{RQ_SW1_MATRIX} is empty")
    latest = industry.ffill().iloc[-1].dropna()
    if latest.empty:
        raise RuntimeError(f"{RQ_SW1_MATRIX} latest row has no industry values")

    calendar = adapter.get_matrix(TRADING_CALENDAR_MATRIX, warn_stale=False)
    if calendar.empty:
        raise RuntimeError(f"{TRADING_CALENDAR_MATRIX} is empty")
    calendar.index = pd.DatetimeIndex(pd.to_datetime(calendar.index)).normalize()
    open_mask = calendar.astype(float).fillna(0.0).max(axis=1).gt(0)
    dates = pd.DatetimeIndex(calendar.index[open_mask]).sort_values()
    dates = dates[dates <= end]
    if dates.empty:
        raise RuntimeError(f"no trading calendar dates <= {end.date()}")

    panel = pd.DataFrame(
        np.repeat(latest.to_numpy(dtype=float)[None, :], len(dates), axis=0),
        index=pd.DatetimeIndex(dates, name="date"),
        columns=latest.index,
    )
    builder = MatrixBuilder(
        matrix_root=MATRIX_ROOT,
        temp_matrix_root=TEMP_ROOT,
    )
    path = builder.build_temp_frame(
        matrix_df=panel,
        matrix_name=STATIC_SW1_MATRIX,
        md_meta={
            "matrix_source": "RiceQuant index_components SW1 latest snapshot",
            "transform_desc": (
                "temp matrix for RiceQuant static SW1 industry code: use latest RQ SW1 industry "
                "assignment as a static classification on every trading day, matching "
                "old SINGLE_FACTORS_DAILY simple_neutralization_d which joined "
                "mkt.cn_eq_stock_basicinfo_all without a date dimension"
            ),
            "raw_path": ".data/matrix/ricequant_cn_eq_stock_industry_sw1_firstindustrycode.parquet",
            "raw_fields": ["latest stock -> SW1 firstindustrycode state"],
            "extract_snippet": "build_temp_matrices.py::build_static_sw1",
            "scope": "A 股全市场 legacy static SW1 classification",
            "frequency": "1d",
            "known_limitations": [
                "用于基础因子五口径 post_processing 的旧静态行业口径复现；matrix 名按数据语义命名，不绑定研究项目名",
                "故意不做 PIT 行业截断；旧脚本使用无日期维度的 basicinfo_all 静态行业",
                "公式内部需要 PIT 行业的因子仍直接依赖 RQ SW1 base matrix",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            "exploration/build_temp_matrices.py --factors <FACTOR_CODE>"
        ),
        upstream_matrices=[
            RQ_SW1_MATRIX,
            TRADING_CALENDAR_MATRIX,
        ],
        user="agent",
        version="v1",
    )
    return {
        "matrix": STATIC_SW1_MATRIX,
        "action": "rebuilt",
        "shape": list(panel.shape),
        "date_min": str(panel.index.min().date()),
        "date_max": str(panel.index.max().date()),
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


_QUARTER_END_MMDD = {"0331", "0630", "0930", "1231"}


def _pit_resolve_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    """MultiIndex(ann_date, biz_date) → biz_date × stock, last revision per biz_date."""
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        return df
    ann_name, biz_name = df.index.names[:2]
    biz_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(biz_name)))
    ann_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(ann_name)))
    quarter_mask = biz_values.strftime("%m%d").isin(_QUARTER_END_MMDD)
    if not bool(np.any(quarter_mask)):
        return pd.DataFrame(dtype=float)
    positions = np.flatnonzero(quarter_mask)
    order = np.lexsort((ann_values.asi8[positions], biz_values.asi8[positions]))
    ordered = df.iloc[positions[order]]
    ordered_biz = pd.DatetimeIndex(biz_values[positions][order], name="biz_date")
    out = ordered.groupby(ordered_biz, sort=True).last()
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _report_period_lag_label(label, quarters: int):
    dt = pd.Timestamp(label)
    quarter_ends = ("0331", "0630", "0930", "1231")
    mmdd = dt.strftime("%m%d")
    if mmdd not in quarter_ends:
        return pd.NaT
    absolute_quarter = int(dt.year) * 4 + quarter_ends.index(mmdd)
    lagged = absolute_quarter - int(quarters)
    year = lagged // 4
    mmdd_out = quarter_ends[lagged % 4]
    return pd.Timestamp(f"{year}{mmdd_out}")


def _report_period_lag_frame(values: pd.DataFrame, quarters: int) -> pd.DataFrame:
    if values.empty:
        return values
    source = values.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=values.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    lag_index = pd.DatetimeIndex(
        [_report_period_lag_label(x, quarters) for x in pd.DatetimeIndex(pd.to_datetime(values.index))],
        name=values.index.name,
    )
    out = source.reindex(lag_index)
    out.index = values.index
    return out.reindex(columns=values.columns)


def _ttm_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """Convert YTD cumulative values to TTM at each report period.

    TTM(Q) = YTD(Q) + Annual(prev_year) - YTD(same_Q_prev_year)
    Each quarter needs a different lag to reach the previous annual (Q4):
      Q1 → lag 1, Q2 → lag 2, Q3 → lag 3, Q4 = annual directly.
    Same quarter last year is always lag 4.
    """
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    lag_2q = _report_period_lag_frame(source, 2)
    lag_3q = _report_period_lag_frame(source, 3)
    lag_4q = _report_period_lag_frame(source, 4)

    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "1231"] = source.loc[mmdd == "1231"]
    out.loc[mmdd == "0930"] = source.loc[mmdd == "0930"] + lag_3q.loc[mmdd == "0930"] - lag_4q.loc[mmdd == "0930"]
    out.loc[mmdd == "0630"] = source.loc[mmdd == "0630"] + lag_2q.loc[mmdd == "0630"] - lag_4q.loc[mmdd == "0630"]
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"] + lag_1q.loc[mmdd == "0331"] - lag_4q.loc[mmdd == "0331"]
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _rolling_non_nan_mean(df: pd.DataFrame, window: int) -> pd.DataFrame:
    if df.empty:
        return df
    numeric = df.apply(pd.to_numeric, errors="coerce")
    result = numeric.rolling(int(window), min_periods=1).mean()
    result.columns.name = df.columns.name
    return result


def _recover_ann_dates(source_matrix: pd.DataFrame) -> dict[tuple, pd.Timestamp]:
    """Extract (biz_date, stock) → min ann_date (first visibility) from raw PIT matrix.

    Uses MIN because each biz_date's data first appears in its own quarter's report
    and then reappears as comparative data in later reports.  PIT visibility starts
    at the first appearance.
    """
    if not isinstance(source_matrix.index, pd.MultiIndex):
        return {}
    biz_vals = pd.DatetimeIndex(pd.to_datetime(source_matrix.index.get_level_values(1)))
    quarter_mask = biz_vals.strftime("%m%d").isin(_QUARTER_END_MMDD)
    subset = source_matrix.loc[quarter_mask]
    if subset.empty:
        return {}
    long = subset.stack(future_stack=True).reset_index()
    long.columns = ["ann_date", "biz_date", "stock", "value"]
    long = long.dropna(subset=["value"])
    long["ann_date"] = pd.to_datetime(long["ann_date"])
    long["biz_date"] = pd.to_datetime(long["biz_date"])
    min_ann = long.groupby(["biz_date", "stock"])["ann_date"].min()
    return {(biz, stk): ann for (biz, stk), ann in min_ann.items()}


def _build_pit_multiindex(ratio: pd.DataFrame, ann_map: dict[tuple, pd.Timestamp]) -> pd.DataFrame:
    """Convert biz_date × stock ratio to MultiIndex(ann_date, biz_date) × stock sparse panel."""
    rows = []
    for biz_date in ratio.index:
        biz_ts = pd.Timestamp(biz_date)
        for stock in ratio.columns:
            val = ratio.at[biz_date, stock]
            if pd.isna(val):
                continue
            ann_ts = ann_map.get((biz_ts, stock))
            if ann_ts is None:
                ann_ts = biz_ts + pd.DateOffset(months=4)
            rows.append((ann_ts, biz_ts, stock, val))
    if not rows:
        return pd.DataFrame(dtype=float)
    long = pd.DataFrame(rows, columns=["ann_date", "biz_date", "symbol", "value"])
    pivot = long.pivot_table(index=["ann_date", "biz_date"], columns="symbol", values="value", aggfunc="last")
    pivot.index.names = ["ann_date", "biz_date"]
    return pivot


def _roe_ttm_upstream_paths() -> list[Path]:
    return [
        path for path in [
            MATRIX_ROOT / f"{_M_NP_DEDUCT}.parquet",
            MATRIX_ROOT / f"{_M_EQUITY_PARENT}.parquet",
        ]
        if path.exists()
    ]


def build_roe_ttm(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROE_TTM PIT matrix (source_type: factor): TTM deducted NP / 4Q avg equity."""
    upstream = _roe_ttm_upstream_paths()
    if not force and _is_fresh(ROE_TTM_MATRIX, target_end=end, upstream_paths=upstream):
        return {"matrix": ROE_TTM_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    np_raw = pd.read_parquet(MATRIX_ROOT / f"{_M_NP_DEDUCT}.parquet")
    eq_raw = pd.read_parquet(MATRIX_ROOT / f"{_M_EQUITY_PARENT}.parquet")

    np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
    eq_biz = _pit_resolve_by_biz(eq_raw).apply(pd.to_numeric, errors="coerce")

    np_ttm = _ttm_from_ytd(np_biz)
    eq_avg = _rolling_non_nan_mean(eq_biz, 4)

    np_ttm, eq_avg = np_ttm.align(eq_avg, join="outer", axis=0)
    np_ttm, eq_avg = np_ttm.align(eq_avg, join="outer", axis=1)

    eq_avg_positive = eq_avg.where(eq_avg > 0)
    complete_mask = np_ttm.notna() & eq_avg_positive.notna()
    ratio = (np_ttm / eq_avg_positive).where(complete_mask)

    ann_map_np = _recover_ann_dates(np_raw)
    ann_map_eq = _recover_ann_dates(eq_raw)
    ann_map: dict[tuple, pd.Timestamp] = {}
    for key in set(ann_map_np) | set(ann_map_eq):
        candidates = [v for v in [ann_map_np.get(key), ann_map_eq.get(key)] if v is not None]
        if candidates:
            ann_map[key] = max(candidates)

    pit_panel = _build_pit_multiindex(ratio, ann_map)
    if pit_panel.empty:
        raise RuntimeError("ROE_TTM matrix build produced no data")

    pit_panel.columns = [normalize_symbol(c) for c in pit_panel.columns]

    builder = MatrixBuilder(matrix_root=MATRIX_ROOT, temp_matrix_root=TEMP_ROOT)
    path = builder.build_factor_frame(
        matrix_df=pit_panel,
        matrix_name=ROE_TTM_MATRIX,
        owner_code=OWNER_CODE,
        rebuild_hint=(
            ".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            "exploration/build_temp_matrices.py --factors ROE_TTM"
        ),
        upstream_matrices=[_M_NP_DEDUCT, _M_EQUITY_PARENT],
        md_meta={
            "matrix_source": "ricequant IS (net_profit_deduct) + BS (equity_parent)",
            "transform_desc": (
                "ROE_TTM = TTM扣非归母净利润 / 最近四季滚动均值股东权益. "
                "numerator: _ttm_from_ytd(ricequant IS net_profit_deduct_non_recurring_pnl); "
                "denominator: rolling_4q_mean(ricequant BS equity_parent_company); "
                "denominator_positive filter applied."
            ),
            "derivation": "ROE_TTM = TTM(net_profit_deduct) / rolling_4q_mean(equity_parent)",
            "extract_snippet": "build_temp_matrices.py::build_roe_ttm",
            "scope": "A 股全市场",
            "frequency": "event",
        },
        user="agent",
        version="v1",
    )
    return {
        "matrix": ROE_TTM_MATRIX,
        "action": "rebuilt",
        "shape": list(pit_panel.shape),
        "biz_date_range": [
            str(pit_panel.index.get_level_values("biz_date").min().date()),
            str(pit_panel.index.get_level_values("biz_date").max().date()),
        ],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


# ---------------------------------------------------------------------------
# Generic helpers for factor matrix builds
# ---------------------------------------------------------------------------

def _load_biz(matrix_name: str) -> pd.DataFrame:
    """Load a PIT matrix → resolve to biz_date × stock, numeric."""
    raw = pd.read_parquet(MATRIX_ROOT / f"{matrix_name}.parquet")
    return _pit_resolve_by_biz(raw).apply(pd.to_numeric, errors="coerce")


def _load_raw_pit(matrix_name: str) -> pd.DataFrame:
    """Load raw PIT matrix (for ann_date recovery)."""
    return pd.read_parquet(MATRIX_ROOT / f"{matrix_name}.parquet")


def _quarter_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """Convert YTD cumulative values to single-quarter values.

    Q1 = YTD_Q1 (first quarter is the YTD itself)
    Q_n = YTD_Q_n - YTD_{Q_{n-1}}  (for Q2, Q3, Q4)
    """
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    # Q1: single quarter = YTD_Q1
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"]
    # Q2/Q3/Q4: single quarter = current YTD - previous quarter YTD
    for qe in ("0630", "0930", "1231"):
        mask = mmdd == qe
        out.loc[mask] = source.loc[mask].values - lag_1q.loc[mask].values
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _merge_ann_maps(*raw_dfs: pd.DataFrame) -> dict[tuple, pd.Timestamp]:
    """Merge ann_date maps from multiple raw PIT matrices — take max for PIT safety."""
    maps = [_recover_ann_dates(df) for df in raw_dfs]
    all_keys: set[tuple] = set()
    for m in maps:
        all_keys.update(m.keys())
    merged: dict[tuple, pd.Timestamp] = {}
    for key in all_keys:
        candidates = [m[key] for m in maps if key in m]
        if candidates:
            merged[key] = max(candidates)
    return merged


def _align_all(*dfs: pd.DataFrame) -> list[pd.DataFrame]:
    """Align multiple DataFrames on both axes (outer join)."""
    if len(dfs) < 2:
        return list(dfs)
    result = list(dfs)
    for i in range(1, len(result)):
        result[0], result[i] = result[0].align(result[i], join="outer", axis=0)
        result[0], result[i] = result[0].align(result[i], join="outer", axis=1)
    # Re-align all to the final shape of [0]
    for i in range(1, len(result)):
        result[i] = result[i].reindex(index=result[0].index, columns=result[0].columns)
    return result


def _finalize_factor_matrix(
    ratio: pd.DataFrame,
    ann_map: dict[tuple, pd.Timestamp],
    matrix_name: str,
    upstream_matrices: list[str],
    transform_desc: str,
    derivation: str,
) -> tuple[pd.DataFrame, Path]:
    """Common finalization: PIT MultiIndex, normalize symbols, write."""
    pit_panel = _build_pit_multiindex(ratio, ann_map)
    if pit_panel.empty:
        raise RuntimeError(f"{matrix_name} matrix build produced no data")
    pit_panel.columns = [normalize_symbol(c) for c in pit_panel.columns]

    builder = MatrixBuilder(matrix_root=MATRIX_ROOT, temp_matrix_root=TEMP_ROOT)
    path = builder.build_factor_frame(
        matrix_df=pit_panel,
        matrix_name=matrix_name,
        owner_code=OWNER_CODE,
        rebuild_hint=(
            f".venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/"
            f"exploration/build_temp_matrices.py --factors {matrix_name.split('_')[-1].upper()}"
        ),
        upstream_matrices=upstream_matrices,
        md_meta={
            "matrix_source": "ricequant financial statements",
            "transform_desc": transform_desc,
            "derivation": derivation,
            "extract_snippet": f"build_temp_matrices.py::build_{matrix_name.split('_')[-1]}()",
            "scope": "A 股全市场",
            "frequency": "event",
        },
        user="agent",
        version="v1",
    )
    return pit_panel, path


def _factor_matrix_upstream_paths(upstream_matrices: list[str]) -> list[Path]:
    return [p for p in [MATRIX_ROOT / f"{m}.parquet" for m in upstream_matrices] if p.exists()]


def _adj_np_q(np_parent_biz: pd.DataFrame, nonrec_biz: pd.DataFrame) -> pd.DataFrame:
    """Adjusted quarterly NP = quarter(NP_parent) - quarter(NONREC), fillna=0 for NONREC."""
    np_q = _quarter_from_ytd(np_parent_biz)
    nonrec_q = _quarter_from_ytd(nonrec_biz)
    np_q, nonrec_q = np_q.align(nonrec_q, join="outer", axis=0)
    np_q, nonrec_q = np_q.align(nonrec_q, join="outer", axis=1)
    return np_q - nonrec_q.fillna(0)


def _adj_np_ttm(np_parent_biz: pd.DataFrame, nonrec_biz: pd.DataFrame) -> pd.DataFrame:
    """Adjusted TTM NP = TTM(NP_parent) - TTM(NONREC), fillna=0 for NONREC."""
    np_ttm = _ttm_from_ytd(np_parent_biz)
    nonrec_ttm = _ttm_from_ytd(nonrec_biz)
    np_ttm, nonrec_ttm = np_ttm.align(nonrec_ttm, join="outer", axis=0)
    np_ttm, nonrec_ttm = np_ttm.align(nonrec_ttm, join="outer", axis=1)
    return np_ttm - nonrec_ttm.fillna(0)


# ---------------------------------------------------------------------------
# Factor matrix build functions (Tier 1: composite financial ratios)
# ---------------------------------------------------------------------------

def build_roe_q(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROE_Q factor matrix: single-quarter adjusted NP / equity_parent (positive only)."""
    upstream = [_M_NP_PARENT, _M_NONREC_PNL, _M_EQUITY_PARENT]
    if not force and _is_fresh(ROE_Q_MATRIX, target_end=end,
                               upstream_paths=_factor_matrix_upstream_paths(upstream)):
        return {"matrix": ROE_Q_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    np_raw = _load_raw_pit(_M_NP_PARENT)
    nonrec_raw = _load_raw_pit(_M_NONREC_PNL)
    eq_raw = _load_raw_pit(_M_EQUITY_PARENT)

    np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
    nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
    eq_biz = _pit_resolve_by_biz(eq_raw).apply(pd.to_numeric, errors="coerce")

    numerator = _adj_np_q(np_biz, nonrec_biz)
    denominator = eq_biz

    numerator, denominator = numerator.align(denominator, join="outer", axis=0)
    numerator, denominator = numerator.align(denominator, join="outer", axis=1)

    denom_positive = denominator.where(denominator > 0)
    complete_mask = numerator.notna() & denom_positive.notna()
    ratio = (numerator / denom_positive).where(complete_mask)

    ann_map = _merge_ann_maps(np_raw, nonrec_raw, eq_raw)
    pit_panel, path = _finalize_factor_matrix(
        ratio, ann_map, ROE_Q_MATRIX, upstream,
        transform_desc="ROE_Q = 单季度调整净利润(NP_parent - NONREC) / 归母权益(正值). denominator_positive filter.",
        derivation="ROE_Q = quarter(NP_parent - NONREC) / equity_parent [positive only]",
    )
    return {
        "matrix": ROE_Q_MATRIX, "action": "rebuilt", "shape": list(pit_panel.shape),
        "biz_date_range": [str(pit_panel.index.get_level_values("biz_date").min().date()),
                           str(pit_panel.index.get_level_values("biz_date").max().date())],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def build_roa_q(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROA_Q factor matrix: single-quarter adjusted NP / total_assets."""
    upstream = [_M_NP_PARENT, _M_NONREC_PNL, _M_TOTAL_ASSETS]
    if not force and _is_fresh(ROA_Q_MATRIX, target_end=end,
                               upstream_paths=_factor_matrix_upstream_paths(upstream)):
        return {"matrix": ROA_Q_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    np_raw = _load_raw_pit(_M_NP_PARENT)
    nonrec_raw = _load_raw_pit(_M_NONREC_PNL)
    ta_raw = _load_raw_pit(_M_TOTAL_ASSETS)

    np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
    nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
    ta_biz = _pit_resolve_by_biz(ta_raw).apply(pd.to_numeric, errors="coerce")

    numerator = _adj_np_q(np_biz, nonrec_biz)
    denominator = ta_biz

    numerator, denominator = numerator.align(denominator, join="outer", axis=0)
    numerator, denominator = numerator.align(denominator, join="outer", axis=1)

    complete_mask = numerator.notna() & denominator.notna() & (denominator != 0)
    ratio = (numerator / denominator).where(complete_mask)

    ann_map = _merge_ann_maps(np_raw, nonrec_raw, ta_raw)
    pit_panel, path = _finalize_factor_matrix(
        ratio, ann_map, ROA_Q_MATRIX, upstream,
        transform_desc="ROA_Q = 单季度调整净利润(NP_parent - NONREC) / 总资产.",
        derivation="ROA_Q = quarter(NP_parent - NONREC) / total_assets",
    )
    return {
        "matrix": ROA_Q_MATRIX, "action": "rebuilt", "shape": list(pit_panel.shape),
        "biz_date_range": [str(pit_panel.index.get_level_values("biz_date").min().date()),
                           str(pit_panel.index.get_level_values("biz_date").max().date())],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def build_roa_ttm(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROA_TTM factor matrix: TTM adjusted NP / rolling 4Q avg total_assets."""
    upstream = [_M_NP_PARENT, _M_NONREC_PNL, _M_TOTAL_ASSETS]
    if not force and _is_fresh(ROA_TTM_MATRIX, target_end=end,
                               upstream_paths=_factor_matrix_upstream_paths(upstream)):
        return {"matrix": ROA_TTM_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    np_raw = _load_raw_pit(_M_NP_PARENT)
    nonrec_raw = _load_raw_pit(_M_NONREC_PNL)
    ta_raw = _load_raw_pit(_M_TOTAL_ASSETS)

    np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
    nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
    ta_biz = _pit_resolve_by_biz(ta_raw).apply(pd.to_numeric, errors="coerce")

    numerator = _adj_np_ttm(np_biz, nonrec_biz)
    denominator = _rolling_non_nan_mean(ta_biz, 4)

    numerator, denominator = numerator.align(denominator, join="outer", axis=0)
    numerator, denominator = numerator.align(denominator, join="outer", axis=1)

    complete_mask = numerator.notna() & denominator.notna() & (denominator != 0)
    ratio = (numerator / denominator).where(complete_mask)

    ann_map = _merge_ann_maps(np_raw, nonrec_raw, ta_raw)
    pit_panel, path = _finalize_factor_matrix(
        ratio, ann_map, ROA_TTM_MATRIX, upstream,
        transform_desc="ROA_TTM = TTM调整净利润(NP_parent - NONREC) / 4季滚动均值总资产.",
        derivation="ROA_TTM = TTM(NP_parent - NONREC) / rolling_4q_mean(total_assets)",
    )
    return {
        "matrix": ROA_TTM_MATRIX, "action": "rebuilt", "shape": list(pit_panel.shape),
        "biz_date_range": [str(pit_panel.index.get_level_values("biz_date").min().date()),
                           str(pit_panel.index.get_level_values("biz_date").max().date())],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def _compute_debt(bs_matrices: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Compute DEBT = sum of 8 BS debt items, fillna=0 each."""
    debt_items = [
        _M_SHORT_TERM_LOANS, _M_FIN_LIABILITIES, _M_NON_CURRENT_DUE_1Y,
        _M_SHORT_TERM_DEBT, _M_LONG_TERM_LOANS, _M_BOND_PAYABLE,
        _M_LONG_TERM_PAYABLE, _M_LIABILITIES_FOR_SALE,
    ]
    result = None
    for name in debt_items:
        item = bs_matrices[name]
        if result is None:
            result = item.fillna(0)
        else:
            result, item = result.align(item.fillna(0), join="outer", axis=0)
            result, item = result.align(item, join="outer", axis=1)
            result = result.fillna(0) + item.fillna(0)
    return result


_ROIC_UPSTREAM_IS = [_M_OPPROFIT, _M_INCOME_TAX, _M_FIN_EXPENSE]
_ROIC_UPSTREAM_BS = [_M_TOTAL_ASSETS, _M_TOTAL_LIABILITIES]
_ROIC_UPSTREAM_DEBT = [
    _M_SHORT_TERM_LOANS, _M_FIN_LIABILITIES, _M_NON_CURRENT_DUE_1Y,
    _M_SHORT_TERM_DEBT, _M_LONG_TERM_LOANS, _M_BOND_PAYABLE,
    _M_LONG_TERM_PAYABLE, _M_LIABILITIES_FOR_SALE,
]
_ROIC_ALL_UPSTREAM = _ROIC_UPSTREAM_IS + _ROIC_UPSTREAM_BS + _ROIC_UPSTREAM_DEBT


def build_roic_q(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROIC_Q: (OP_Q - TAX_Q + FIN_EXP_Q) / (TA - TL + DEBT_Q)."""
    if not force and _is_fresh(ROIC_Q_MATRIX, target_end=end,
                               upstream_paths=_factor_matrix_upstream_paths(_ROIC_ALL_UPSTREAM)):
        return {"matrix": ROIC_Q_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    raw_dfs = {m: _load_raw_pit(m) for m in _ROIC_ALL_UPSTREAM}
    biz_dfs = {m: _pit_resolve_by_biz(raw_dfs[m]).apply(pd.to_numeric, errors="coerce")
               for m in _ROIC_ALL_UPSTREAM}

    # Numerator: NOPAT_Q = OP_Q - TAX_Q + FIN_EXP_Q
    op_q = _quarter_from_ytd(biz_dfs[_M_OPPROFIT])
    tax_q = _quarter_from_ytd(biz_dfs[_M_INCOME_TAX])
    fin_exp_q = _quarter_from_ytd(biz_dfs[_M_FIN_EXPENSE])
    op_q, tax_q = op_q.align(tax_q.fillna(0), join="outer", axis=0)
    op_q, tax_q = op_q.align(tax_q, join="outer", axis=1)
    op_q, fin_exp_q = op_q.align(fin_exp_q.fillna(0), join="outer", axis=0)
    op_q, fin_exp_q = op_q.align(fin_exp_q, join="outer", axis=1)
    nopat_q = op_q - tax_q.fillna(0) + fin_exp_q.fillna(0)

    # Denominator: IC_Q = TA - TL + DEBT_Q
    ta = biz_dfs[_M_TOTAL_ASSETS]
    tl = biz_dfs[_M_TOTAL_LIABILITIES]
    debt_q = _compute_debt({m: biz_dfs[m] for m in _ROIC_UPSTREAM_DEBT})
    ta, tl = ta.align(tl, join="outer", axis=0)
    ta, tl = ta.align(tl, join="outer", axis=1)
    ta, debt_q = ta.align(debt_q, join="outer", axis=0)
    ta, debt_q = ta.align(debt_q, join="outer", axis=1)
    ic_q = ta - tl.fillna(0) + debt_q.fillna(0)

    nopat_q, ic_q = nopat_q.align(ic_q, join="outer", axis=0)
    nopat_q, ic_q = nopat_q.align(ic_q, join="outer", axis=1)

    complete_mask = nopat_q.notna() & ic_q.notna() & (ic_q != 0)
    ratio = (nopat_q / ic_q).where(complete_mask)

    ann_map = _merge_ann_maps(*raw_dfs.values())
    pit_panel, path = _finalize_factor_matrix(
        ratio, ann_map, ROIC_Q_MATRIX, _ROIC_ALL_UPSTREAM,
        transform_desc="ROIC_Q = 单季度NOPAT(OP-TAX+FIN_EXP) / 投入资本(TA-TL+DEBT).",
        derivation="ROIC_Q = quarter(OP - TAX + FIN_EXP) / (TA - TL + DEBT_Q)",
    )
    return {
        "matrix": ROIC_Q_MATRIX, "action": "rebuilt", "shape": list(pit_panel.shape),
        "biz_date_range": [str(pit_panel.index.get_level_values("biz_date").min().date()),
                           str(pit_panel.index.get_level_values("biz_date").max().date())],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def build_roic_ttm(*, force: bool, end: pd.Timestamp) -> dict[str, object]:
    """Build ROIC_TTM: TTM(OP - TAX + FIN_EXP) / rolling_4q_mean(TA - TL + DEBT)."""
    if not force and _is_fresh(ROIC_TTM_MATRIX, target_end=end,
                               upstream_paths=_factor_matrix_upstream_paths(_ROIC_ALL_UPSTREAM)):
        return {"matrix": ROIC_TTM_MATRIX, "action": "skip_fresh", "end": str(end.date())}

    raw_dfs = {m: _load_raw_pit(m) for m in _ROIC_ALL_UPSTREAM}
    biz_dfs = {m: _pit_resolve_by_biz(raw_dfs[m]).apply(pd.to_numeric, errors="coerce")
               for m in _ROIC_ALL_UPSTREAM}

    # Numerator: NOPAT_TTM = TTM(OP) - TTM(TAX) + TTM(FIN_EXP)
    op_ttm = _ttm_from_ytd(biz_dfs[_M_OPPROFIT])
    tax_ttm = _ttm_from_ytd(biz_dfs[_M_INCOME_TAX])
    fin_exp_ttm = _ttm_from_ytd(biz_dfs[_M_FIN_EXPENSE])
    op_ttm, tax_ttm = op_ttm.align(tax_ttm.fillna(0), join="outer", axis=0)
    op_ttm, tax_ttm = op_ttm.align(tax_ttm, join="outer", axis=1)
    op_ttm, fin_exp_ttm = op_ttm.align(fin_exp_ttm.fillna(0), join="outer", axis=0)
    op_ttm, fin_exp_ttm = op_ttm.align(fin_exp_ttm, join="outer", axis=1)
    nopat_ttm = op_ttm - tax_ttm.fillna(0) + fin_exp_ttm.fillna(0)

    # Denominator: IC_TTM_AVG = rolling_4q_mean(TA) - rolling_4q_mean(TL) + DEBT_TTM_AVG
    ta_avg = _rolling_non_nan_mean(biz_dfs[_M_TOTAL_ASSETS], 4)
    tl_avg = _rolling_non_nan_mean(biz_dfs[_M_TOTAL_LIABILITIES], 4)
    debt_items_avg = {m: _rolling_non_nan_mean(biz_dfs[m], 4) for m in _ROIC_UPSTREAM_DEBT}
    debt_avg = _compute_debt(debt_items_avg)
    ta_avg, tl_avg = ta_avg.align(tl_avg, join="outer", axis=0)
    ta_avg, tl_avg = ta_avg.align(tl_avg, join="outer", axis=1)
    ta_avg, debt_avg = ta_avg.align(debt_avg, join="outer", axis=0)
    ta_avg, debt_avg = ta_avg.align(debt_avg, join="outer", axis=1)
    ic_ttm_avg = ta_avg - tl_avg.fillna(0) + debt_avg.fillna(0)

    nopat_ttm, ic_ttm_avg = nopat_ttm.align(ic_ttm_avg, join="outer", axis=0)
    nopat_ttm, ic_ttm_avg = nopat_ttm.align(ic_ttm_avg, join="outer", axis=1)

    complete_mask = nopat_ttm.notna() & ic_ttm_avg.notna() & (ic_ttm_avg != 0)
    ratio = (nopat_ttm / ic_ttm_avg).where(complete_mask)

    ann_map = _merge_ann_maps(*raw_dfs.values())
    pit_panel, path = _finalize_factor_matrix(
        ratio, ann_map, ROIC_TTM_MATRIX, _ROIC_ALL_UPSTREAM,
        transform_desc="ROIC_TTM = TTM NOPAT(OP-TAX+FIN_EXP) / 4季滚动均值投入资本(TA-TL+DEBT).",
        derivation="ROIC_TTM = TTM(OP - TAX + FIN_EXP) / rolling_4q_mean(TA - TL + DEBT)",
    )
    return {
        "matrix": ROIC_TTM_MATRIX, "action": "rebuilt", "shape": list(pit_panel.shape),
        "biz_date_range": [str(pit_panel.index.get_level_values("biz_date").min().date()),
                           str(pit_panel.index.get_level_values("biz_date").max().date())],
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build owner temp matrices for legacy_single_factors_daily")
    parser.add_argument("--factors", default="", help="Comma-separated factor codes selected for this run")
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    factors = _parse_factor_codes(args.factors)
    needed = _needed_matrices(factors)
    result: dict[str, object] = {
        "factors": sorted(factors),
        "needed": sorted(needed),
        "results": [],
        "started_at": datetime.now().isoformat(timespec="seconds"),
    }
    if STATIC_SW1_MATRIX in needed:
        result["results"].append(build_static_sw1(force=bool(args.force), end=_date_arg(args.end)))
    if NP_ADJUST_MATRIX in needed:
        result["results"].append(build_np_adjust(force=bool(args.force), end=_date_arg(args.end)))
    if FUND_MKTCAP_CHG_MATRIX in needed:
        result["results"].append(build_fund_mktcap_chg(force=bool(args.force), end=_date_arg(args.end)))
    if UEPERC_MATRIX in needed:
        result["results"].append(build_ueperc(force=bool(args.force), end=_date_arg(args.end)))
    if ROE_TTM_MATRIX in needed:
        result["results"].append(build_roe_ttm(force=bool(args.force), end=_date_arg(args.end)))
    if ROE_Q_MATRIX in needed:
        result["results"].append(build_roe_q(force=bool(args.force), end=_date_arg(args.end)))
    if ROA_Q_MATRIX in needed:
        result["results"].append(build_roa_q(force=bool(args.force), end=_date_arg(args.end)))
    if ROA_TTM_MATRIX in needed:
        result["results"].append(build_roa_ttm(force=bool(args.force), end=_date_arg(args.end)))
    if ROIC_Q_MATRIX in needed:
        result["results"].append(build_roic_q(force=bool(args.force), end=_date_arg(args.end)))
    if ROIC_TTM_MATRIX in needed:
        result["results"].append(build_roic_ttm(force=bool(args.force), end=_date_arg(args.end)))

    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
