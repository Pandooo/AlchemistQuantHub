"""Build TEAM fund leading-effect factor matrices from Gild fund holdings."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from build_industry_flow_matrix import (
    MATRIX_ROOT,
    _attach_industry,
    _build_deltas,
    _dedupe_panel_columns,
    _load_active_equity_fund_info,
    _load_active_equity_funds,
    _load_portfolio,
)
from quant_core.data.adapter import MatrixAdapter, raw_to_matrix


NEGOTIABLE_MV_MATRIX = "gild_cn_eq_stock_valuation_1d_negotiablemv"
MATRIX_FUND_T_SCORE = "gild_cn_fund_portfolio_quarterly_t_leading_score"
MATRIX_INDUSTRY_T_SCORE = "gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score"


def _period_ann_dates(holdings: pd.DataFrame) -> pd.Series:
    return holdings.groupby("reportdate")["infopubldate"].max().sort_index()


def _load_float_mv(reportdates: pd.DatetimeIndex) -> pd.DataFrame:
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="secucode", auto_update=False)
    panel = adapter.load_state_panel(
        NEGOTIABLE_MV_MATRIX,
        calendar=reportdates,
    )
    return _dedupe_panel_columns(panel)


def _stock_hotness(holdings: pd.DataFrame) -> pd.DataFrame:
    reportdates = pd.DatetimeIndex(holdings["reportdate"].drop_duplicates().sort_values())
    mv = _load_float_mv(reportdates)
    total_mv = mv.sum(axis=1, min_count=1)
    mv_long = mv.stack(future_stack=True).rename("negotiablemv").reset_index()
    mv_long.columns = ["reportdate", "stockcode", "negotiablemv"]
    mv_long["mv_share"] = mv_long["negotiablemv"] / mv_long["reportdate"].map(total_mv)

    stock_fund_counts = (
        holdings.groupby(["reportdate", "stockcode"])["fundcode"]
        .nunique()
        .rename("holding_fund_count")
        .reset_index()
    )
    period_fund_counts = holdings.groupby("reportdate")["fundcode"].nunique()
    stock_fund_counts["holding_fund_share"] = (
        stock_fund_counts["holding_fund_count"]
        / stock_fund_counts["reportdate"].map(period_fund_counts)
    )
    hot = stock_fund_counts.merge(
        mv_long[["reportdate", "stockcode", "mv_share"]],
        on=["reportdate", "stockcode"],
        how="left",
    )
    hot = hot.dropna(subset=["mv_share"])
    hot["stock_hot"] = hot["holding_fund_share"] - hot["mv_share"]
    hot = hot.sort_values(["stockcode", "reportdate"])
    hot["delta_stock_hot"] = hot.groupby("stockcode")["stock_hot"].diff()
    return hot.dropna(subset=["delta_stock_hot"])


def _fund_t_scores(holdings: pd.DataFrame, hot: pd.DataFrame) -> pd.DataFrame:
    fund_periods = (
        holdings[["fundcode", "reportdate"]]
        .drop_duplicates()
        .sort_values(["fundcode", "reportdate"])
    )
    fund_periods["next_reportdate"] = fund_periods.groupby("fundcode")["reportdate"].shift(-1)
    prev_holdings = holdings.merge(fund_periods, on=["fundcode", "reportdate"], how="left")
    prev_holdings = prev_holdings.dropna(subset=["next_reportdate"])
    prev_holdings["next_reportdate"] = pd.to_datetime(prev_holdings["next_reportdate"]).dt.normalize()

    contrib = prev_holdings.merge(
        hot[["reportdate", "stockcode", "delta_stock_hot"]].rename(
            columns={"reportdate": "next_reportdate"}
        ),
        on=["next_reportdate", "stockcode"],
        how="left",
    )
    contrib = contrib.dropna(subset=["delta_stock_hot", "ratioinnv"])
    contrib["iflt_raw"] = contrib["ratioinnv"] * contrib["delta_stock_hot"]
    raw_score = (
        contrib.groupby(["fundcode", "next_reportdate"])["iflt_raw"]
        .sum()
        .rename("iflt_raw")
        .reset_index()
        .rename(columns={"next_reportdate": "reportdate"})
        .sort_values(["fundcode", "reportdate"])
    )

    raw_score["t_leading_score"] = (
        raw_score.groupby("fundcode")["iflt_raw"]
        .rolling(3, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
    )
    ann_dates = _period_ann_dates(holdings)
    raw_score["infopubldate"] = raw_score["reportdate"].map(ann_dates)
    raw_score["fund_symbol"] = raw_score["fundcode"].astype(str).str.zfill(6) + ".OF"
    return raw_score.dropna(subset=["infopubldate", "t_leading_score"])


def _industry_t_scores(
    holdings: pd.DataFrame,
    fund_scores: pd.DataFrame,
) -> pd.DataFrame:
    deltas = _build_deltas(holdings)
    mapped = _attach_industry(deltas)
    if mapped.empty:
        return pd.DataFrame(
            columns=["infopubldate", "reportdate", "industry_index_code", "t_leading_score"]
        )

    joined = mapped.merge(
        fund_scores[["fundcode", "reportdate", "t_leading_score"]],
        on=["fundcode", "reportdate"],
        how="left",
    )
    joined = joined.dropna(subset=["t_leading_score"])
    joined["signed_fund_score"] = joined["delta_w"] * joined["t_leading_score"]
    ann_dates = _period_ann_dates(holdings)
    grouped = (
        joined.groupby(["reportdate", "industry_index_code"])
        .agg(
            t_leading_score=("signed_fund_score", "mean"),
            contributing_funds=("fundcode", "nunique"),
        )
        .reset_index()
    )
    grouped["infopubldate"] = grouped["reportdate"].map(ann_dates)
    grouped = grouped.dropna(subset=["infopubldate"])
    return grouped.sort_values(["infopubldate", "industry_index_code"])


def build_frames() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object]]:
    fund_info = _load_active_equity_fund_info()
    active_funds = _load_active_equity_funds()
    active_main_funds = set(fund_info["maincode"])
    holdings = _load_portfolio(active_funds, fund_info)
    hot = _stock_hotness(holdings)
    fund_scores = _fund_t_scores(holdings, hot)
    industry_scores = _industry_t_scores(holdings, fund_scores)
    summary = {
        "active_candidate_fund_count": len(active_funds),
        "active_fund_count": len(active_main_funds),
        "holding_rows": int(len(holdings)),
        "holding_funds": int(holdings["fundcode"].nunique()) if len(holdings) else 0,
        "stock_hot_rows": int(len(hot)),
        "fund_score_rows": int(len(fund_scores)),
        "fund_score_funds": int(fund_scores["fundcode"].nunique()) if len(fund_scores) else 0,
        "industry_score_rows": int(len(industry_scores)),
        "industry_count": int(industry_scores["industry_index_code"].nunique())
        if len(industry_scores)
        else 0,
        "start": str(industry_scores["infopubldate"].min().date())
        if len(industry_scores)
        else None,
        "end": str(industry_scores["infopubldate"].max().date())
        if len(industry_scores)
        else None,
    }
    return fund_scores, industry_scores, summary


def _md_meta(field_name: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": "gild.cn_fund_portfolio + gild.cn_fund_basicinfo + gild stock valuation",
        "transform_desc": (
            "TEAM p21 leading-effect factor: stock_hot = holding fund count share "
            "- negotiable market value share; IFL raw = W(t-1) dot delta_stock_hot(t); "
            f"MA3 -> {field_name}"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "TEAM industry rotation fund T factor data repair",
        "raw_path": ".data/raw/gild/cn_fund_portfolio/",
        "raw_fields": [
            "fundcode",
            "stockcode",
            "reportdate",
            "infopubldate",
            "serialnumber",
            "investtype",
            "ratioinnv",
        ],
        "extract_snippet": (
            "active equity funds from cn_fund_basicinfo: investmenttype=16, "
            "fundnature=1, non-FOF, non-pension, and style in stock / flexible "
            "allocation / partial-stock hybrid; duplicate share classes collapse "
            "to maincode with one representative disclosure per period; "
            "MF_KeyStockPortfolio rows keep serialnumber <= 10 and investtype "
            "in (1,2); stock hotness uses top-holding fund count share minus "
            "negotiablemv share; fund score is MA3 of previous holding weights "
            "times current stock-hotness change."
        ),
        "scope": "公募主动权益基金 / 中信一级行业",
        "time_range": "",
        "adjusted": "not applicable",
        "frequency": "quarterly disclosure event OTV",
        "known_limitations": [
            "基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移",
            "季报仅前十大重仓股, W(t-1) 仅覆盖前十大持仓权重",
            "基金池按用户确认的股票型、灵活配置型、偏股混合型映射到 Gild invest_style_name; 发起式基金未默认剔除",
            "stock_hot 的流通市值占比使用 gild negotiablemv, 与报告 Wind 口径可能有供应商差异",
        ],
    }


def write_matrices(fund_scores: pd.DataFrame, industry_scores: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    fund_symbols = sorted(fund_scores["fund_symbol"].drop_duplicates())
    paths.extend(
        raw_to_matrix(
            raw_df=fund_scores,
            matrix_name=MATRIX_FUND_T_SCORE,
            form="OTV",
            fields_spec={
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "reportdate",
                "symbol_col": "fund_symbol",
                "field": "t_leading_score",
                "symbols": fund_symbols,
            },
            md_meta=_md_meta("fund t_leading_score", today),
            matrix_root=MATRIX_ROOT,
            user="agent",
            version="v1",
        )
    )

    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    paths.extend(
        raw_to_matrix(
            raw_df=industry_scores,
            matrix_name=MATRIX_INDUSTRY_T_SCORE,
            form="OTV",
            fields_spec={
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "reportdate",
                "symbol_col": "industry_index_code",
                "field": "t_leading_score",
                "symbols": industry_symbols,
            },
            md_meta=_md_meta("industry mean(delta_w * fund t_leading_score)", today),
            matrix_root=MATRIX_ROOT,
            user="agent",
            version="v1",
        )
    )
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    fund_scores, industry_scores, summary = build_frames()
    for key, value in summary.items():
        print(f"{key}: {value}")
    if args.dry_run:
        return
    for path in write_matrices(fund_scores, industry_scores):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
