"""Build TEAM fund leading-effect matrices from Wind fund holdings."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import MatrixAdapter, raw_to_matrix
from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_PORTFOLIO_DIR = ROOT / ".data" / "raw" / "wind" / "cn_fund_stock_portfolio"
RAW_BASICINFO = ROOT / ".data" / "raw" / "wind" / "cn_fund_basicinfo" / "all.parquet"
MATRIX_ROOT = ROOT / ".data" / "matrix"

MARKET_VALUE_MATRIX = "wind_cn_eq_stock_valinfo_1d_s_dq_mv"
INDUSTRY_STATE_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
INDEX_INDUSTRY_MAP_MATRIX = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"

MATRIX_FUND_T_SCORE = "wind_cn_fund_portfolio_quarterly_t_leading_score"
MATRIX_INDUSTRY_T_SCORE = "wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score"

ACTIVE_FUND_TEXT_FIELDS = [
    "f_info_fullname",
    "f_info_name",
    "f_info_benchmark",
    "f_info_investscope",
    "f_info_investobject",
    "investstrategy",
    "risk_return",
    "management_risk",
    "redemption_risk",
]
KEY_STOCK_TOP_N = 10
SIGNIFICANT_DELTA_THRESHOLD = 0.05


def _dedupe_panel_columns(panel: pd.DataFrame) -> pd.DataFrame:
    if not panel.columns.has_duplicates:
        return panel
    return panel.T.groupby(level=0, sort=False).last().T


def _contains_partial_stock(frame: pd.DataFrame) -> pd.Series:
    hit = pd.Series(False, index=frame.index)
    for field in ACTIVE_FUND_TEXT_FIELDS:
        if field in frame:
            hit = hit | frame[field].fillna("").astype(str).str.contains("偏股", regex=False)
    return hit


def _load_active_equity_fund_info() -> pd.DataFrame:
    if not RAW_BASICINFO.exists():
        raise FileNotFoundError(f"missing raw file: {RAW_BASICINFO}")

    cols = [
        "wind_code",
        "f_info_firstinvesttype",
        "f_info_firstinveststyle",
        "f_info_type",
        "f_info_isinitial",
        "is_indexfund",
        "f_info_setupdate",
        "f_info_maturitydate",
        "f_info_delistdate",
        *ACTIVE_FUND_TEXT_FIELDS,
    ]
    basic = pd.read_parquet(RAW_BASICINFO, columns=cols)
    basic["wind_code"] = basic["wind_code"].astype(str).str.upper()
    for field in ["f_info_setupdate", "f_info_maturitydate", "f_info_delistdate"]:
        basic[field] = pd.to_datetime(basic[field], errors="coerce").dt.normalize()
    basic["f_info_isinitial"] = pd.to_numeric(basic["f_info_isinitial"], errors="coerce")
    basic["is_indexfund"] = pd.to_numeric(basic["is_indexfund"], errors="coerce")

    stock_type = basic["f_info_firstinvesttype"].fillna("").eq("股票型")
    flexible = basic["f_info_firstinveststyle"].fillna("").eq("灵活配置型")
    partial_stock = _contains_partial_stock(basic)
    active_style = stock_type | flexible | partial_stock
    active = basic.loc[
        basic["f_info_type"].fillna("").eq("契约型开放式")
        & basic["f_info_isinitial"].eq(1)
        & basic["is_indexfund"].ne(1)
        & active_style
    ].copy()
    return active


def _portfolio_paths() -> list[Path]:
    paths = [path for path in sorted(RAW_PORTFOLIO_DIR.glob("*.parquet")) if path.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_PORTFOLIO_DIR}")
    return paths


def _load_portfolio(active_info: pd.DataFrame) -> pd.DataFrame:
    active_funds = set(active_info["wind_code"])
    lifecycle = active_info[
        ["wind_code", "f_info_setupdate", "f_info_maturitydate", "f_info_delistdate"]
    ].copy()
    frames: list[pd.DataFrame] = []
    cols = [
        "wind_code",
        "s_info_stockwindcode",
        "f_prt_enddate",
        "ann_date",
        "f_prt_stkvaluetonav",
        "f_prt_stkvalue",
        "f_prt_stkquantity",
    ]
    for path in _portfolio_paths():
        part = pd.read_parquet(path, columns=cols)
        part["wind_code"] = part["wind_code"].astype(str).str.upper()
        part = part[part["wind_code"].isin(active_funds)]
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(
            columns=[
                "fundcode",
                "stockcode",
                "reportdate",
                "infopubldate",
                "ratioinnv",
                "stock_value",
                "stock_quantity",
            ]
        )

    df = pd.concat(frames, ignore_index=True)
    df = df.rename(
        columns={
            "wind_code": "fundcode",
            "s_info_stockwindcode": "stockcode",
            "f_prt_enddate": "reportdate",
            "ann_date": "infopubldate",
            "f_prt_stkvaluetonav": "ratioinnv",
            "f_prt_stkvalue": "stock_value",
            "f_prt_stkquantity": "stock_quantity",
        }
    )
    df["fundcode"] = df["fundcode"].astype(str).str.upper()
    df["stockcode"] = df["stockcode"].astype(str).str.upper()
    df["reportdate"] = pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize()
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    for field in ["ratioinnv", "stock_value", "stock_quantity"]:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    df = df.dropna(subset=["fundcode", "stockcode", "reportdate", "infopubldate", "ratioinnv"])
    df = df[df["stockcode"].str.fullmatch(r"\d{6}\.(SH|SZ|BJ)")]
    if df["ratioinnv"].dropna().abs().quantile(0.95) > 1:
        df["ratioinnv"] = df["ratioinnv"] / 100.0

    lifecycle = lifecycle.rename(
        columns={
            "wind_code": "fundcode",
            "f_info_setupdate": "setup_date",
            "f_info_maturitydate": "maturity_date",
            "f_info_delistdate": "delist_date",
        }
    )
    df = df.merge(lifecycle, on="fundcode", how="left")
    established = df["setup_date"].isna() | (df["reportdate"] >= df["setup_date"])
    before_maturity = df["maturity_date"].isna() | (df["reportdate"] <= df["maturity_date"])
    before_delist = df["delist_date"].isna() | (df["reportdate"] <= df["delist_date"])
    df = df[established & before_maturity & before_delist].copy()

    grouped = (
        df.groupby(["fundcode", "reportdate", "infopubldate", "stockcode"], as_index=False)
        .agg(
            ratioinnv=("ratioinnv", "sum"),
            stock_value=("stock_value", "sum"),
            stock_quantity=("stock_quantity", "sum"),
        )
        .sort_values(
            ["fundcode", "reportdate", "infopubldate", "ratioinnv"],
            ascending=[True, True, True, False],
        )
    )
    grouped["rank_in_fund_period"] = grouped.groupby(
        ["fundcode", "reportdate", "infopubldate"]
    )["ratioinnv"].rank(method="first", ascending=False)
    top = grouped[grouped["rank_in_fund_period"] <= KEY_STOCK_TOP_N].copy()
    return top.drop(columns=["rank_in_fund_period"]).sort_values(
        ["fundcode", "reportdate", "infopubldate", "stockcode"]
    )


def _period_ann_dates(holdings: pd.DataFrame) -> pd.Series:
    return holdings.groupby("reportdate")["infopubldate"].max().sort_index()


def _load_market_value(reportdates: pd.DatetimeIndex) -> pd.DataFrame:
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False)
    panel = adapter.load_state_panel(
        MARKET_VALUE_MATRIX,
        calendar=reportdates,
    )
    return _dedupe_panel_columns(panel)


def _stock_hotness(holdings: pd.DataFrame) -> pd.DataFrame:
    reportdates = pd.DatetimeIndex(holdings["reportdate"].drop_duplicates().sort_values())
    mv = _load_market_value(reportdates)
    total_mv = mv.sum(axis=1, min_count=1)
    mv_long = mv.stack(future_stack=True).rename("market_value").reset_index()
    mv_long.columns = ["reportdate", "stockcode", "market_value"]
    mv_long["mv_share"] = mv_long["market_value"] / mv_long["reportdate"].map(total_mv)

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
    raw_score["fund_symbol"] = raw_score["fundcode"]
    return raw_score.dropna(subset=["infopubldate", "t_leading_score"])


def _build_deltas(holdings: pd.DataFrame) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for fundcode, fund_df in holdings.groupby("fundcode", sort=False):
        periods = (
            fund_df[["reportdate", "infopubldate"]]
            .drop_duplicates()
            .sort_values(["reportdate", "infopubldate"])
        )
        prev: pd.Series | None = None
        for period in periods.itertuples(index=False):
            mask = (fund_df["reportdate"] == period.reportdate) & (
                fund_df["infopubldate"] == period.infopubldate
            )
            current = fund_df.loc[mask, ["stockcode", "ratioinnv"]].set_index("stockcode")[
                "ratioinnv"
            ]
            if prev is None:
                prev = current
                continue

            stocks = current.index.union(prev.index)
            cur = current.reindex(stocks).fillna(0.0)
            prv = prev.reindex(stocks).fillna(0.0)
            delta = cur - prv
            rows.append(
                pd.DataFrame(
                    {
                        "fundcode": fundcode,
                        "reportdate": period.reportdate,
                        "infopubldate": period.infopubldate,
                        "stockcode": stocks.astype(str),
                        "delta_ratioinnv": delta.to_numpy(dtype="float64"),
                    }
                )
            )
            prev = current

    if not rows:
        return pd.DataFrame(
            columns=["fundcode", "reportdate", "infopubldate", "stockcode", "delta_ratioinnv"]
        )
    deltas = pd.concat(rows, ignore_index=True)
    deltas = deltas[deltas["delta_ratioinnv"].abs() >= SIGNIFICANT_DELTA_THRESHOLD]
    deltas = deltas[deltas["delta_ratioinnv"] != 0]
    deltas["delta_w"] = (deltas["delta_ratioinnv"] > 0).map({True: 1.0, False: -1.0})
    return deltas


def _industry_code_to_index_symbol() -> dict[int, str]:
    path = MATRIX_ROOT / f"{INDEX_INDUSTRY_MAP_MATRIX}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"missing matrix: {path}")
    mapping = pd.read_parquet(path).iloc[0]
    out = {}
    for index_symbol, industry_code in mapping.dropna().items():
        out[int(industry_code)] = str(index_symbol)
    return out


def _attach_industry(deltas: pd.DataFrame) -> pd.DataFrame:
    if deltas.empty:
        return deltas.assign(industry_index_code=pd.Series(dtype="object"))

    dates = pd.DatetimeIndex(deltas["infopubldate"].drop_duplicates().sort_values())
    stocks = sorted(deltas["stockcode"].drop_duplicates().astype(str))
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False)
    industry_panel = adapter.load_state_panel(
        INDUSTRY_STATE_MATRIX,
        calendar=dates,
        universe=stocks,
    )
    industry_panel = _dedupe_panel_columns(industry_panel).dropna(axis=1, how="all")

    long_industry = (
        industry_panel.stack(future_stack=True)
        .rename("firstindustrycode")
        .reset_index()
    )
    long_industry.columns = ["infopubldate", "stockcode", "firstindustrycode"]
    long_industry["firstindustrycode"] = pd.to_numeric(
        long_industry["firstindustrycode"], errors="coerce"
    )
    code_to_index = _industry_code_to_index_symbol()
    long_industry["industry_index_code"] = (
        long_industry["firstindustrycode"].round().astype("Int64").map(code_to_index)
    )

    merged = deltas.merge(long_industry, on=["infopubldate", "stockcode"], how="left")
    return merged.dropna(subset=["industry_index_code"])


def _industry_t_scores(holdings: pd.DataFrame, fund_scores: pd.DataFrame) -> pd.DataFrame:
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
    return grouped.dropna(subset=["infopubldate"]).sort_values(
        ["infopubldate", "industry_index_code"]
    )


def build_frames() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object]]:
    active_info = _load_active_equity_fund_info()
    holdings = _load_portfolio(active_info)
    hot = _stock_hotness(holdings) if not holdings.empty else pd.DataFrame()
    fund_scores = _fund_t_scores(holdings, hot) if not hot.empty else pd.DataFrame()
    industry_scores = (
        _industry_t_scores(holdings, fund_scores) if not fund_scores.empty else pd.DataFrame()
    )
    summary = {
        "active_fund_count": int(active_info["wind_code"].nunique()),
        "holding_rows": int(len(holdings)),
        "holding_funds": int(holdings["fundcode"].nunique()) if len(holdings) else 0,
        "holding_stocks": int(holdings["stockcode"].nunique()) if len(holdings) else 0,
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
        "matrix_source": "wind.cn_fund_stock_portfolio + wind.cn_fund_basicinfo + wind stock valuation",
        "transform_desc": (
            "TEAM p21 strategy-derived leading-effect factor: stock_hot = holding "
            "fund count share - Wind market value share; IFL raw = W(t-1) dot "
            f"delta_stock_hot(t); MA3 -> {field_name}"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "TEAM strict Wind fund T factor data repair",
        "raw_path": ".data/raw/wind/cn_fund_stock_portfolio/",
        "raw_fields": [
            "wind_code",
            "s_info_stockwindcode",
            "f_prt_enddate",
            "ann_date",
            "f_prt_stkvaluetonav",
            "f_prt_stkvalue",
            "f_prt_stkquantity",
        ],
        "extract_snippet": (
            "active equity funds from Wind cn_fund_basicinfo option A: "
            "f_info_type=契约型开放式, is_indexfund!=1, f_info_isinitial=1, "
            "and stock type / flexible allocation / text contains 偏股; collapse "
            "duplicate share classes by initial-share flag; for each fund disclosure "
            "keep top 10 stocks by f_prt_stkvaluetonav; stock hotness uses holding "
            "fund count share minus all-market wind s_dq_mv share; fund score is MA3 "
            "of previous top-holding weights times current stock-hotness change; industry score "
            "is mean(delta_w * fund_score)."
        ),
        "scope": "Wind A 方案公募主动权益基金 / 中信一级行业",
        "time_range": "",
        "adjusted": "not applicable",
        "frequency": "quarterly disclosure event OTV",
        "known_limitations": [
            "这是 TEAM 策略派生矩阵, 不是基础 raw-state matrix; 基础事实源为 wind_cn_fund_stock_portfolio_ootv_long",
            "基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移",
            "Wind 持仓表缺少 Gild serialnumber, 前十大重仓用本期持仓占净值比例排序取得",
            "Wind 未提供 Gild maincode, 重复份额治理使用 f_info_isinitial=1",
            "stock_hot 市值占比使用 Wind s_dq_mv, 是否等同原文流通市值需在 align 审查",
        ],
    }


def write_matrices(fund_scores: pd.DataFrame, industry_scores: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    fund_symbols = sorted(fund_scores["fund_symbol"].drop_duplicates().astype(str))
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
    rebuild_catalog(MATRIX_ROOT)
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
